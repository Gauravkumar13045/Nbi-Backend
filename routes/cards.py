from datetime import date
import secrets

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy.exc import IntegrityError

from extensions import db
from models.account import Account
from models.payment_card import PaymentCard
from utils.decorators import token_required

cards_bp = Blueprint("cards", __name__, url_prefix="/api/cards")
CARD_TYPES = {"signature", "gold", "silver"}


@cards_bp.route("", methods=["GET"])
@token_required
def list_cards(current_user):
    cards = (
        PaymentCard.query.filter_by(user_id=current_user.id)
        .order_by(PaymentCard.created_at.desc())
        .all()
    )
    return jsonify({"success": True, "cards": [card.to_dict() for card in cards]}), 200


@cards_bp.route("", methods=["POST"])
@token_required
def create_demo_card(current_user):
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

    card_type = str(data.get("card_type") or "signature").strip().lower()
    if card_type not in CARD_TYPES:
        return jsonify({"success": False, "error": "Invalid card design."}), 400

    try:
        account = (
            Account.query.filter_by(id=account_id, user_id=current_user.id)
            .with_for_update()
            .first()
        )
        if not account:
            return jsonify({"success": False, "error": "Account not found."}), 404
        if (account.account_status or "").lower() != "active":
            return jsonify({"success": False, "error": "Only active accounts can have a demo card."}), 400
        if PaymentCard.query.filter_by(account_id=account.id).first():
            return jsonify({"success": False, "error": "A card already exists for this account."}), 409

        today = date.today()
        expires_on = today.replace(year=today.year + 5, day=1)
        card = PaymentCard(
            user_id=current_user.id,
            account_id=account.id,
            last_four=str(secrets.randbelow(10000)).zfill(4),
            card_type=card_type,
            holder_name=current_user.username,
            status="active",
            expires_on=expires_on,
        )
        db.session.add(card)
        db.session.commit()
        return jsonify({"success": True, "card": card.to_dict()}), 201
    except IntegrityError:
        db.session.rollback()
        return jsonify({"success": False, "error": "A card already exists for this account."}), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to create demo card")
        return jsonify({"success": False, "error": "Unable to create demo card."}), 500


@cards_bp.route("/<int:card_id>/status", methods=["PATCH"])
@token_required
def update_card_status(current_user, card_id):
    data = request.get_json(silent=True)
    status = data.get("status") if isinstance(data, dict) else None
    if status not in {"active", "frozen"}:
        return jsonify({"success": False, "error": "Status must be active or frozen."}), 400

    try:
        card = (
            PaymentCard.query.filter_by(id=card_id, user_id=current_user.id)
            .with_for_update()
            .first()
        )
        if not card:
            return jsonify({"success": False, "error": "Card not found."}), 404

        card.status = status
        db.session.commit()
        return jsonify({"success": True, "card": card.to_dict()}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to update demo card status")
        return jsonify({"success": False, "error": "Unable to update card status."}), 500
