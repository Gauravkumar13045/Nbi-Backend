from decimal import Decimal, InvalidOperation
import re
import secrets
from datetime import datetime, timedelta

from flask import Blueprint, current_app, jsonify, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash

from services.MobileRecharge_service import (
    RechargeServiceError,
    get_recharge_plans,
)
from extensions import db
from models.account import Account
from models.mobile_recharge import MobileRecharge
from models.transaction import Transaction
from models.user import User
from utils.decorators import token_required

mobile_recharge_bp = Blueprint(
    "mobile_recharge", __name__, url_prefix="/api/mobile-recharge"
)
QUOTE_SALT = "mobile-recharge-plan-v1"
ALLOWED_OPERATORS = {"jio", "airtel", "vi", "bsnl"}


class RechargePaymentError(Exception):
    def __init__(self, message, status_code=400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _quote_serializer():
    return URLSafeTimedSerializer(current_app.config["JWT_SECRET_KEY"], salt=QUOTE_SALT)


@mobile_recharge_bp.route("/plans", methods=["GET"])
@token_required
def fetch_recharge_plans(current_user):
    operator = request.args.get("operator")
    circle = request.args.get("circle")

    try:
        plans = get_recharge_plans(operator, circle)
        serializer = _quote_serializer()
        quoted_plans = []
        for index, plan in enumerate(plans):
            if not isinstance(plan, dict):
                quoted_plans.append(plan)
                continue

            quoted_plan = dict(plan)
            plan_id = str(
                plan.get("id")
                or plan.get("plan_id")
                or plan.get("planId")
                or f"{operator.strip().lower()}-{index}"
            )
            quoted_plan["recharge_plan_id"] = plan_id
            raw_amount = (
                plan.get("price")
                or plan.get("amount")
                or plan.get("recharge_amount")
                or plan.get("cost")
            )
            try:
                amount = Decimal(str(raw_amount))
                if (
                    amount.is_finite()
                    and amount > 0
                    and amount.as_tuple().exponent >= -2
                ):
                    quoted_plan["recharge_quote"] = serializer.dumps(
                        {
                            "user_id": current_user.id,
                            "operator": operator.strip().lower(),
                            "circle": (circle or "").strip(),
                            "amount": str(amount.quantize(Decimal("0.01"))),
                            "plan_id": plan_id,
                            "quote_id": secrets.token_urlsafe(16),
                        }
                    )
            except (InvalidOperation, TypeError, ValueError):
                pass
            quoted_plans.append(quoted_plan)

        return jsonify({"success": True, "plans": quoted_plans}), 200
    except ValueError as error:
        return jsonify({"success": False, "error": str(error)}), 400
    except RechargeServiceError as error:
        return (
            jsonify({"success": False, "error": error.message}),
            error.status_code,
        )
    except Exception:
        current_app.logger.exception("Unexpected error fetching mobile recharge plans")
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Unable to fetch recharge plans. Please try again.",
                }
            ),
            500,
        )


@mobile_recharge_bp.route("/pay", methods=["POST"])
@token_required
def pay_simulated_recharge(current_user):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Invalid JSON body."}), 400

    account_id = data.get("account_id")
    if isinstance(account_id, bool):
        return jsonify({"success": False, "error": "Invalid account ID."}), 400
    try:
        account_id = int(account_id)
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Invalid account ID."}), 400
    if account_id <= 0:
        return jsonify({"success": False, "error": "Invalid account ID."}), 400

    mobile_number = str(data.get("mobile_number") or "").strip()
    operator = str(data.get("operator") or "").strip().lower()
    circle = str(data.get("circle") or "").strip()
    plan_id = str(data.get("plan_id") or "").strip()
    transaction_pin = str(data.get("transaction_pin") or "")
    quote_token = data.get("quote_token")

    if not re.fullmatch(r"[6-9][0-9]{9}", mobile_number):
        return jsonify({"success": False, "error": "Enter a valid mobile number."}), 400
    if operator not in ALLOWED_OPERATORS or not circle or len(circle) > 100:
        return jsonify({"success": False, "error": "Invalid operator or circle."}), 400
    if not plan_id or len(plan_id) > 150:
        return jsonify({"success": False, "error": "Invalid recharge plan."}), 400
    if not re.fullmatch(r"[0-9]{6}", transaction_pin):
        return (
            jsonify({"success": False, "error": "Enter your 6-digit transaction PIN."}),
            400,
        )
    if not isinstance(quote_token, str) or not quote_token:
        return (
            jsonify({"success": False, "error": "Recharge plan quote is missing."}),
            400,
        )

    try:
        quote = _quote_serializer().loads(quote_token, max_age=600)
    except SignatureExpired:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Plan quote expired. Please select the plan again.",
                }
            ),
            400,
        )
    except BadSignature:
        return jsonify({"success": False, "error": "Invalid recharge plan quote."}), 400

    if (
        quote.get("user_id") != current_user.id
        or quote.get("operator") != operator
        or quote.get("circle") != circle
        or quote.get("plan_id") != plan_id
    ):
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Selected plan does not match this recharge.",
                }
            ),
            400,
        )

    try:
        amount = Decimal(str(quote.get("amount")))
        if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -2:
            raise InvalidOperation
        amount = amount.quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return jsonify({"success": False, "error": "Invalid recharge amount."}), 400

    try:
        user = User.query.filter_by(id=current_user.id).with_for_update().first()
        if not user:
            raise RechargePaymentError("User not found.", 404)
        now = datetime.utcnow()
        if user.pin_locked_until and user.pin_locked_until > now:
            raise RechargePaymentError(
                "Transaction PIN is temporarily locked. Try again later.", 423
            )
        if user.pin_locked_until and user.pin_locked_until <= now:
            user.pin_locked_until = None
            user.pin_failed_attempts = 0
        if not user.transaction_pin_hash:
            raise RechargePaymentError("Please create your transaction PIN first.", 403)
        if not check_password_hash(user.transaction_pin_hash, transaction_pin):
            user.pin_failed_attempts = (user.pin_failed_attempts or 0) + 1
            if user.pin_failed_attempts >= 5:
                user.pin_locked_until = now + timedelta(minutes=15)
            db.session.commit()
            if user.pin_locked_until:
                raise RechargePaymentError(
                    "Too many incorrect PIN attempts. Your PIN is locked for 15 minutes.",
                    423,
                )
            raise RechargePaymentError("Incorrect transaction PIN.", 401)

        user.pin_failed_attempts = 0
        user.pin_locked_until = None

        existing_recharge = (
            MobileRecharge.query.filter_by(quote_token=quote_token)
            .with_for_update()
            .first()
        )
        if existing_recharge:
            raise RechargePaymentError(
                "This recharge quote has already been used.", 409
            )

        account = (
            Account.query.filter_by(id=account_id, user_id=user.id)
            .with_for_update()
            .first()
        )
        if not account:
            raise RechargePaymentError("Payment account not found.", 404)
        if (account.account_status or "").lower() != "active":
            raise RechargePaymentError("Selected account is not active.")
        if account.currency != "INR":
            raise RechargePaymentError("Only INR accounts are supported.")

        balance = Decimal(str(account.balance))
        if balance < amount:
            raise RechargePaymentError("Insufficient account balance.")

        account.balance = balance - amount
        account.last_transaction_at = now
        reference_id = f"RCH-{secrets.token_hex(8).upper()}"
        transaction = Transaction(
            sender_account_id=account.id,
            receiver_account_id=None,
            amount=amount,
            transaction_type="debit",
            transaction_status="completed",
            reference_id=reference_id,
            description=f"Mobile recharge - {operator.upper()} {mobile_number}",
            created_at=now,
        )
        db.session.add(transaction)
        db.session.flush()

        recharge = MobileRecharge(
            user_id=user.id,
            account_id=account.id,
            transaction_id=transaction.id,
            quote_token=quote_token,
            mobile_number=mobile_number,
            operator=operator,
            circle=circle,
            plan_id=plan_id,
            amount=amount,
            status="simulated",
            reference_id=reference_id,
            created_at=now,
        )
        db.session.add(recharge)
        db.session.commit()

        return (
            jsonify(
                {
                    "success": True,
                    "simulated": True,
                    "message": "Simulated payment recorded. No telecom operator was contacted.",
                    "reference_id": reference_id,
                    "status": recharge.status,
                    "recharge": recharge.to_dict(),
                    "transaction": {
                        "id": transaction.id,
                        "reference_id": transaction.reference_id,
                        "amount": str(transaction.amount),
                        "transaction_type": transaction.transaction_type,
                        "transaction_status": transaction.transaction_status,
                        "created_at": transaction.created_at.isoformat(),
                    },
                    "account": {
                        "id": account.id,
                        "balance": str(account.balance),
                        "currency": account.currency,
                    },
                }
            ),
            200,
        )

    except RechargePaymentError as error:
        db.session.rollback()
        return jsonify({"success": False, "error": error.message}), error.status_code
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unexpected error processing mobile recharge")
        return (
            jsonify(
                {"success": False, "error": "Recharge payment could not be completed."}
            ),
            500,
        )
