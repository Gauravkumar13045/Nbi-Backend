from flask import Blueprint, request, jsonify

from utils.decorators import token_required
from services.bill_service import (
    fetch_bill,
    pay_bill,
    get_bill_history,
    BillServiceError,
)

bills_bp = Blueprint("bills", __name__, url_prefix="/api/bills")


@bills_bp.route("/fetch", methods=["POST"])
@token_required
def fetch_bill_route(current_user):

    data = request.get_json(silent=True) or {}

    category = data.get("category")
    biller_id = data.get("biller_id")
    consumer_number = data.get("consumer_number")

    try:
        result = fetch_bill(
            user_id=current_user.id,
            category=category,
            biller_id=biller_id,
            consumer_number=consumer_number,
        )

        return (
            jsonify(
                {
                    "success": True,
                    "message": "Bill fetched successfully.",
                    **result,
                }
            ),
            200,
        )

    except BillServiceError as error:
        return (
            jsonify(
                {
                    "success": False,
                    "error": error.message,
                }
            ),
            error.status_code,
        )

    except Exception:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Unable to fetch bill. Please try again.",
                }
            ),
            500,
        )


@bills_bp.route("/pay", methods=["POST"])
@token_required
def pay_bill_route(current_user):

    data = request.get_json(silent=True) or {}

    quote_token = data.get("quote_token")
    account_id = data.get("account_id")
    transaction_pin = data.get("transaction_pin")

    try:
        if isinstance(account_id, bool):
            raise BillServiceError("Invalid account ID.")

        account_id = int(account_id)

        result = pay_bill(
            user_id=current_user.id,
            quote_token=quote_token,
            account_id=account_id,
            transaction_pin=transaction_pin,
        )

        return (
            jsonify(
                {
                    "success": True,
                    **result,
                }
            ),
            200,
        )

    except (ValueError, TypeError):
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Invalid account ID.",
                }
            ),
            400,
        )

    except BillServiceError as error:
        return (
            jsonify(
                {
                    "success": False,
                    "error": error.message,
                }
            ),
            error.status_code,
        )

    except Exception:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Payment could not be completed. Please try again.",
                }
            ),
            500,
        )


@bills_bp.route("/history", methods=["GET"])
@token_required
def bill_history_route(current_user):

    try:
        payments = get_bill_history(current_user.id)

        return (
            jsonify(
                {
                    "success": True,
                    "payments": payments,
                }
            ),
            200,
        )

    except Exception:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Unable to load payment history.",
                }
            ),
            500,
        )
