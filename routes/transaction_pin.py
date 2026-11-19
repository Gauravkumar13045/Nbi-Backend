from flask import Blueprint, request, jsonify
from werkzeug.security import generate_password_hash
from extensions import db
from models.user import User
from utils.decorators import token_required
import re

transaction_pin_bp = Blueprint(
    "transaction_pin", __name__, url_prefix="/api/transaction-pin"
)


# 1. CHECK TRANSACTION PIN STATUS


@transaction_pin_bp.route("/status", methods=["GET"])
@token_required
def get_pin_status(current_user):

    user = db.session.get(User, current_user.id)

    if not user:
        return jsonify({"error": "User not found"}), 404

    return (
        jsonify(
            {
                "success": True,
                "has_pin": bool(user.transaction_pin_hash),
                "pin_locked": bool(user.pin_locked_until),
            }
        ),
        200,
    )


# 2. CREATE TRANSACTION PIN


@transaction_pin_bp.route("", methods=["POST"])
@token_required
def create_transaction_pin(current_user):

    data = request.get_json(silent=True) or {}

    pin = str(data.get("pin", ""))
    confirm_pin = str(data.get("confirm_pin", ""))

    # Validate PIN format
    if not re.fullmatch(r"[0-9]{6}", pin):

        return jsonify({"error": "PIN must contain exactly 6 digits."}), 400

    if pin != confirm_pin:

        return jsonify({"error": "PIN and confirm PIN do not match."}), 400

    # Reject a few very weak PINs
    if pin in {"000000", "111111", "123456"}:

        return jsonify({"error": "Please choose a stronger PIN."}), 400

    try:

        user = User.query.filter_by(id=current_user.id).with_for_update().first()

        if not user:

            return jsonify({"error": "User not found."}), 404

        if user.transaction_pin_hash:

            return jsonify({"error": "Transaction PIN already exists."}), 409

        # Store only the hash
        user.transaction_pin_hash = generate_password_hash(pin)

        user.pin_failed_attempts = 0
        user.pin_locked_until = None

        db.session.commit()

        return (
            jsonify(
                {"success": True, "message": "Transaction PIN created successfully."}
            ),
            201,
        )

    except Exception as error:

        db.session.rollback()

        print("PIN creation error:", error)

        return jsonify({"error": "Unable to create transaction PIN."}), 500
