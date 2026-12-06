from datetime import date, datetime

from extensions import db


class PaymentCard(db.Model):
    __tablename__ = "payment_cards"
    __table_args__ = (
        db.UniqueConstraint("account_id", name="uq_payment_cards_account"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    account_id = db.Column(
        db.Integer, db.ForeignKey("accounts.id"), nullable=False, index=True
    )
    last_four = db.Column(db.String(4), nullable=False)
    card_type = db.Column(db.String(20), nullable=False)
    holder_name = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    expires_on = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    account = db.relationship("Account", foreign_keys=[account_id])

    def to_dict(self):
        return {
            "id": self.id,
            "account_id": self.account_id,
            "account_type": self.account.account_type if self.account else None,
            "account_last_four": (
                self.account.account_number[-4:] if self.account else None
            ),
            "last_four": self.last_four,
            "card_type": self.card_type,
            "holder_name": self.holder_name,
            "status": self.status,
            "valid_thru": self.expires_on.strftime("%m/%y"),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
