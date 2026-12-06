from datetime import datetime

from extensions import db


class MobileRecharge(db.Model):
    __tablename__ = "mobile_recharges"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    account_id = db.Column(
        db.Integer, db.ForeignKey("accounts.id"), nullable=False, index=True
    )
    transaction_id = db.Column(
        db.Integer, db.ForeignKey("transactions.id"), nullable=False, unique=True
    )
    quote_token = db.Column(db.String(512), nullable=False, unique=True)
    mobile_number = db.Column(db.String(10), nullable=False, index=True)
    operator = db.Column(db.String(30), nullable=False)
    circle = db.Column(db.String(100), nullable=False)
    plan_id = db.Column(db.String(150), nullable=False)
    amount = db.Column(db.Numeric(15, 2), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="completed", index=True)
    reference_id = db.Column(db.String(50), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    account = db.relationship("Account", foreign_keys=[account_id])
    transaction = db.relationship("Transaction", foreign_keys=[transaction_id])

    def to_dict(self):
        return {
            "id": self.id,
            "mobile_number": self.mobile_number,
            "operator": self.operator,
            "circle": self.circle,
            "plan_id": self.plan_id,
            "amount": str(self.amount),
            "status": self.status,
            "reference_id": self.reference_id,
            "transaction_id": self.transaction_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
