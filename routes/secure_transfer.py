from flask import Blueprint, request, jsonify
from werkzeug.security import check_password_hash

from extensions import db
from models.user import User
from models.account import Account
from models.transaction import Transaction
from utils.decorators import token_required

from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta
import re
import secrets

secure_transfer_bp = Blueprint(
    "secure_transfer", __name__, url_prefix="/api/transactions"
)


# =========================================
# 1. VERIFY BENEFICIARY
# =========================================


@secure_transfer_bp.route("/verify-beneficiary", methods=["POST"])
@token_required
def verify_beneficiary(current_user):

    data = request.get_json(silent=True) or {}

    account_number = str(data.get("account_number", "")).strip()

    ifsc_code = str(data.get("ifsc_code", "")).strip().upper()

    if not re.fullmatch(r"[0-9]{6,20}", account_number):

        return jsonify({"error": "Enter a valid account number."}), 400

    if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc_code):

        return jsonify({"error": "Enter a valid 11-character IFSC code."}), 400

    receiver_account = Account.query.filter_by(
        account_number=account_number, ifsc_code=ifsc_code
    ).first()

    if not receiver_account:

        return jsonify({"error": "No matching NBI account found."}), 404

    if (receiver_account.account_status or "").lower() != "active":

        return jsonify({"error": "Receiver account is not active."}), 400

    receiver_user = db.session.get(User, receiver_account.user_id)

    if not receiver_user:

        return jsonify({"error": "Account holder not found."}), 404

    return (
        jsonify(
            {
                "success": True,
                "message": "Beneficiary verified successfully.",
                "beneficiary": {
                    "account_holder_name": receiver_user.username,
                    "masked_account_number": "XXXX" + account_number[-4:],
                    "ifsc_code": receiver_account.ifsc_code,
                },
            }
        ),
        200,
    )


# =========================================
# 2. SECURE MONEY TRANSFER
# =========================================


@secure_transfer_bp.route("/transfer", methods=["POST"])
@token_required
def secure_money_transfer(current_user):

    data = request.get_json(silent=True) or {}

    sender_id = data.get("sender_account_id")

    receiver_account_number = str(data.get("receiver_account_number", "")).strip()

    receiver_ifsc = str(data.get("receiver_ifsc", "")).strip().upper()

    raw_amount = data.get("amount")
    description = str(data.get("description") or "Personal Transfer").strip()[:255]

    transaction_pin = str(data.get("transaction_pin", ""))

    # -------------------------------------
    # BASIC VALIDATION
    # -------------------------------------

    if isinstance(sender_id, bool):

        return jsonify({"error": "Invalid sender account."}), 400

    try:
        sender_id = int(sender_id)
    except (ValueError, TypeError):

        return jsonify({"error": "Invalid sender account."}), 400

    if sender_id <= 0:

        return jsonify({"error": "Invalid sender account."}), 400

    if not re.fullmatch(r"[0-9]{6,20}", receiver_account_number):

        return jsonify({"error": "Invalid receiver account number."}), 400

    if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", receiver_ifsc):

        return jsonify({"error": "Invalid receiver IFSC."}), 400

    if not re.fullmatch(r"[0-9]{6}", transaction_pin):

        return jsonify({"error": "Enter your 6-digit transaction PIN."}), 400

    # -------------------------------------
    # AMOUNT VALIDATION
    # -------------------------------------

    try:

        amount = Decimal(str(raw_amount))

        if not amount.is_finite() or amount <= 0:
            raise ValueError("Invalid amount")

        if amount.as_tuple().exponent < -2:
            raise ValueError("Too many decimal places")

        MAX_BALANCE = Decimal("9999999999999.99")

        if amount > MAX_BALANCE:
            raise ValueError("Amount exceeds limit")

    except (InvalidOperation, ValueError, TypeError):

        return (
            jsonify({"error": "Enter a valid amount with up to 2 decimal places."}),
            400,
        )

    try:

        # ---------------------------------
        # LOCK USER ROW FOR PIN CHECK
        # ---------------------------------

        user = User.query.filter_by(id=current_user.id).with_for_update().first()

        if not user:

            return jsonify({"error": "User not found."}), 404

        if not user.transaction_pin_hash:

            return jsonify({"error": "Please create your transaction PIN first."}), 403

        now = datetime.utcnow()

        if user.pin_locked_until:

            if user.pin_locked_until > now:

                db.session.rollback()

                return (
                    jsonify(
                        {
                            "error": "Transaction PIN is temporarily locked. Try again later."
                        }
                    ),
                    423,
                )

            # Previous lock has expired
            user.pin_locked_until = None
            user.pin_failed_attempts = 0

        # ---------------------------------
        # VERIFY PIN
        # ---------------------------------

        if not check_password_hash(user.transaction_pin_hash, transaction_pin):

            user.pin_failed_attempts = (user.pin_failed_attempts or 0) + 1

            remaining_attempts = max(0, 5 - user.pin_failed_attempts)

            if user.pin_failed_attempts >= 5:

                user.pin_locked_until = now + timedelta(minutes=15)

                db.session.commit()

                return (
                    jsonify(
                        {
                            "error": "Too many incorrect PIN attempts. Try again after 15 minutes.",
                            "locked": True,
                        }
                    ),
                    423,
                )

            db.session.commit()

            return (
                jsonify(
                    {
                        "error": "Incorrect transaction PIN.",
                        "remaining_attempts": remaining_attempts,
                    }
                ),
                401,
            )

        # Correct PIN
        user.pin_failed_attempts = 0
        user.pin_locked_until = None

        # ---------------------------------
        # FIND RECEIVER
        # ---------------------------------

        receiver = Account.query.filter_by(
            account_number=receiver_account_number, ifsc_code=receiver_ifsc
        ).first()

        if not receiver:

            db.session.rollback()

            return jsonify({"error": "Receiver account not found."}), 404

        if receiver.id == sender_id:

            db.session.rollback()

            return (
                jsonify({"error": "Sender and receiver accounts cannot be the same."}),
                400,
            )

        # ---------------------------------
        # LOCK BOTH ACCOUNTS IN SAME ORDER
        # ---------------------------------

        locked_accounts = (
            Account.query.filter(Account.id.in_([sender_id, receiver.id]))
            .order_by(Account.id)
            .with_for_update()
            .all()
        )

        account_map = {account.id: account for account in locked_accounts}

        sender = account_map.get(sender_id)
        receiver = account_map.get(receiver.id)

        if not sender or not receiver:

            db.session.rollback()

            return jsonify({"error": "Sender or receiver account not found."}), 404

        # ---------------------------------
        # OWNERSHIP CHECK
        # ---------------------------------

        if sender.user_id != user.id:

            db.session.rollback()

            return jsonify({"error": "You cannot transfer from this account."}), 403

        # ---------------------------------
        # ACCOUNT STATUS CHECK
        # ---------------------------------

        if (sender.account_status or "").lower() != "active":

            db.session.rollback()

            return jsonify({"error": "Sender account is not active."}), 400

        if (receiver.account_status or "").lower() != "active":

            db.session.rollback()

            return jsonify({"error": "Receiver account is not active."}), 400

        # ---------------------------------
        # CURRENCY CHECK
        # ---------------------------------

        if sender.currency != receiver.currency:

            db.session.rollback()

            return jsonify({"error": "Currency mismatch."}), 400

        # ---------------------------------
        # BALANCE CHECK
        # ---------------------------------

        sender_balance = Decimal(str(sender.balance))
        receiver_balance = Decimal(str(receiver.balance))

        if sender_balance < amount:

            db.session.rollback()

            return jsonify({"error": "Insufficient account balance."}), 400

        if receiver_balance + amount > MAX_BALANCE:

            db.session.rollback()

            return jsonify({"error": "Receiver account balance limit exceeded."}), 400

        # ---------------------------------
        # UPDATE BOTH BALANCES
        # ---------------------------------

        sender.balance = sender_balance - amount
        receiver.balance = receiver_balance + amount

        sender.last_transaction_at = now
        receiver.last_transaction_at = now

        # ---------------------------------
        # CREATE TRANSACTION RECORD
        # ---------------------------------

        reference_id = "NBI-" + secrets.token_hex(8).upper()

        transaction = Transaction(
            sender_account_id=sender.id,
            receiver_account_id=receiver.id,
            amount=amount,
            transaction_type="transfer",
            transaction_status="completed",
            reference_id=reference_id,
            description=description,
        )

        db.session.add(transaction)

        # One atomic commit
        db.session.commit()

        return (
            jsonify(
                {
                    "success": True,
                    "message": "Money transferred successfully.",
                    "reference_id": reference_id,
                    "amount": str(amount),
                    "transaction_status": "completed",
                    "receiver": {
                        "account_holder_name": (
                            db.session.get(User, receiver.user_id).username
                        ),
                        "masked_account_number": (
                            "XXXX" + receiver.account_number[-4:]
                        ),
                    },
                    "remaining_balance": str(sender.balance),
                }
            ),
            200,
        )

    except Exception as error:

        db.session.rollback()

        print("Secure transfer error:", error)

        return jsonify({"error": "Transfer could not be completed."}), 500
