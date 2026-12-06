from datetime import datetime
from extensions import db


class BillPayment(db.Model):
    __tablename__ = "bill_payments"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )

    account_id = db.Column(db.Integer, db.ForeignKey("accounts.id"), nullable=True)

    category = db.Column(db.String(50), nullable=False)

    biller_id = db.Column(db.String(100), nullable=False)

    biller_name = db.Column(db.String(150), nullable=False)

    consumer_number = db.Column(db.String(100), nullable=False)

    customer_name = db.Column(db.String(150), nullable=False)

    bill_period = db.Column(db.String(100), nullable=True)

    due_date = db.Column(db.String(30), nullable=True)

    amount = db.Column(db.Numeric(15, 2), nullable=False)

    convenience_fee = db.Column(db.Numeric(15, 2), nullable=False, default=0)

    total_amount = db.Column(db.Numeric(15, 2), nullable=False)

    quote_token = db.Column(db.String(100), unique=True, nullable=False, index=True)

    reference_id = db.Column(db.String(60), unique=True, nullable=True)

    transaction_id = db.Column(
        db.Integer, db.ForeignKey("transactions.id"), nullable=True
    )

    status = db.Column(db.String(20), nullable=False, default="pending", index=True)

    expires_at = db.Column(db.DateTime, nullable=False)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    paid_at = db.Column(db.DateTime, nullable=True)

    account = db.relationship("Account", foreign_keys=[account_id])

    transaction = db.relationship("Transaction", foreign_keys=[transaction_id])

    def to_dict(self):
        return {
            "id": self.id,
            "category": self.category,
            "biller_id": self.biller_id,
            "biller_name": self.biller_name,
            "consumer_number": self.consumer_number,
            "customer_name": self.customer_name,
            "bill_period": self.bill_period,
            "due_date": self.due_date,
            "amount": str(self.amount),
            "convenience_fee": str(self.convenience_fee),
            "total_amount": str(self.total_amount),
            "reference_id": self.reference_id,
            "transaction_id": self.transaction_id,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "paid_at": self.paid_at.isoformat() if self.paid_at else None,
        }
