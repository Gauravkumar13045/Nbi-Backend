from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from models.transaction import Transaction
from models.user import User
from models.account import Account
from sqlalchemy import or_
import secrets
from extensions import db


ANALYTICS_COLORS = {
    "Mobile & Telecom": "#D8B45C",
    "Bills & Utilities": "#ef4444",
    "Transfers": "#f97316",
    "Cash & ATM": "#8b5cf6",
    "Food & Dining": "#22c55e",
    "Transport & Travel": "#3b82f6",
    "Shopping": "#ec4899",
    "Healthcare": "#14b8a6",
    "Education": "#a78bfa",
    "Investments": "#f59e0b",
    "Other": "#6b7280",
}


def _transaction_category(description, transaction_type):
    text = (description or "").strip().lower()
    if "recharge" in text or "mobile" in text or "telecom" in text:
        return "Mobile & Telecom"
    if any(word in text for word in ("bill", "electric", "water", "gas", "utility", "broadband", "dth")):
        return "Bills & Utilities"
    if transaction_type == "transfer" or "transfer" in text:
        return "Transfers"
    if any(word in text for word in ("withdraw", "atm", "cash")):
        return "Cash & ATM"
    if any(word in text for word in ("food", "restaurant", "cafe", "grocery", "swiggy", "zomato")):
        return "Food & Dining"
    if any(word in text for word in ("travel", "uber", "ola", "cab", "metro", "flight", "fuel", "petrol")):
        return "Transport & Travel"
    if any(word in text for word in ("shopping", "amazon", "flipkart", "retail")):
        return "Shopping"
    if any(word in text for word in ("hospital", "medical", "pharmacy", "health")):
        return "Healthcare"
    if any(word in text for word in ("tuition", "school", "college", "education")):
        return "Education"
    if any(word in text for word in ("invest", "mutual fund", "stock")):
        return "Investments"
    return "Other"


def _month_start(value, months_ago):
    month_index = value.year * 12 + value.month - 1 - months_ago
    year, month = divmod(month_index, 12)
    return value.replace(year=year, month=month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)


def get_transaction_analytics(user_id, period="30d"):
    if period not in {"30d", "90d", "12m"}:
        raise ValueError("Unsupported analytics period.")

    account_ids = [
        account.id for account in Account.query.filter_by(user_id=user_id).all()
    ]
    now = datetime.utcnow()
    if period == "30d":
        start = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
        buckets = [
            start + timedelta(days=index)
            for index in range(30)
        ]
        bucket_for = lambda created_at: (created_at.date() - start.date()).days
        label_for = lambda bucket: bucket.strftime("%d %b")
    elif period == "90d":
        start = (now - timedelta(days=89)).replace(hour=0, minute=0, second=0, microsecond=0)
        buckets = [
            start + timedelta(days=index * 7)
            for index in range(13)
        ]
        bucket_for = lambda created_at: min((created_at.date() - start.date()).days // 7, 12)
        label_for = lambda bucket: bucket.strftime("%d %b")
    else:
        buckets = [_month_start(now, offset) for offset in range(11, -1, -1)]
        start = buckets[0]
        bucket_for = lambda created_at: (created_at.year - start.year) * 12 + created_at.month - start.month
        label_for = lambda bucket: bucket.strftime("%b %y")

    trend = [
        {
            "label": label_for(bucket),
            "income": Decimal("0.00"),
            "expense": Decimal("0.00"),
        }
        for bucket in buckets
    ]
    category_totals = {}
    category_counts = {}
    summary_income = Decimal("0.00")
    summary_expense = Decimal("0.00")
    transaction_count = 0
    income_count = 0
    expense_count = 0
    owned_account_ids = set(account_ids)
    transactions = []

    if account_ids:
        transactions = (
            Transaction.query.filter(
                or_(
                    Transaction.sender_account_id.in_(account_ids),
                    Transaction.receiver_account_id.in_(account_ids),
                ),
                Transaction.created_at >= start,
                Transaction.created_at <= now,
                Transaction.transaction_status == "completed",
            )
            .order_by(Transaction.created_at.asc())
            .all()
        )

        for transaction in transactions:
            is_sender = transaction.sender_account_id in owned_account_ids
            is_receiver = transaction.receiver_account_id in owned_account_ids
            if is_sender and is_receiver:
                continue

            amount = Decimal(str(transaction.amount))
            transaction_type = (transaction.transaction_type or "").lower()
            direction = None
            if is_sender and transaction_type in {"debit", "transfer"}:
                direction = "expense"
            elif is_receiver and transaction_type in {"credit", "transfer"}:
                direction = "income"
            if direction is None:
                continue

            transaction_count += 1
            bucket_index = bucket_for(transaction.created_at)
            if bucket_index < 0 or bucket_index >= len(trend):
                continue
            trend[bucket_index][direction] += amount
            if direction == "income":
                summary_income += amount
                income_count += 1
            else:
                summary_expense += amount
                expense_count += 1
                category = _transaction_category(
                    transaction.description, transaction_type
                )
                category_totals[category] = category_totals.get(
                    category, Decimal("0.00")
                ) + amount
                category_counts[category] = category_counts.get(category, 0) + 1

    category_breakdown = []
    for name, amount in sorted(
        category_totals.items(), key=lambda item: item[1], reverse=True
    ):
        percentage = (
            (amount / summary_expense * 100).quantize(Decimal("0.1"))
            if summary_expense
            else Decimal("0.0")
        )
        category_breakdown.append(
            {
                "name": name,
                "amount": str(amount.quantize(Decimal("0.01"))),
                "count": category_counts[name],
                "percentage": float(percentage),
                "color": ANALYTICS_COLORS[name],
            }
        )

    return {
        "period": period,
        "summary": {
            "income": str(summary_income.quantize(Decimal("0.01"))),
            "expense": str(summary_expense.quantize(Decimal("0.01"))),
            "net": str((summary_income - summary_expense).quantize(Decimal("0.01"))),
            "transaction_count": transaction_count,
            "income_count": income_count,
            "expense_count": expense_count,
        },
        "trend": [
            {
                **item,
                "income": str(item["income"].quantize(Decimal("0.01"))),
                "expense": str(item["expense"].quantize(Decimal("0.01"))),
            }
            for item in trend
        ],
        "category_breakdown": category_breakdown,
    }


def get_user_transactions(user_id):
    user = User.query.filter_by(id=user_id).first()
    if not user:
        return None

    accounts = Account.query.filter_by(user_id=user.id).all()
    if not accounts:
        return []

    account_ids = [account.id for account in accounts]

    transactions = (
        Transaction.query.filter(
            or_(
                Transaction.sender_account_id.in_(account_ids),
                Transaction.receiver_account_id.in_(account_ids),
            )
        )
        .order_by(Transaction.created_at.desc())
        .limit(8)
        .all()
    )
    return transactions


def validate_transactions(user_id, account_id, amount, transaction_type):
    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, ValueError, TypeError):
        return {"error": "Invalid amount"}, 400

    if not amount.is_finite() or amount <= 0:
        return {"error": "Amount must be greater than zero"}, 400

    if amount != amount.quantize(Decimal("0.01")):
        return {"error": "Amount cannot have more than two decimal places"}, 400

    user = User.query.filter_by(id=user_id).first()
    if not user:
        return {"error": "User Not Found"}, 404

    account = Account.query.filter_by(id=account_id, user_id=user.id).first()
    if not account:
        return {"error": "Account Not Found"}, 404

    if (account.account_status or "").lower() != "active":
        return {"error": "Account is not active"}, 400

    if not isinstance(transaction_type, str):
        return {"error": "Invalid transaction type"}, 400

    normalized_transaction_type = transaction_type.strip().lower()
    allowed_types = {"credit", "debit"}

    if normalized_transaction_type not in allowed_types:
        return {"error": "Invalid transaction type"}, 400

    return {
        "valid": True,
        "account": account,
        "amount": amount,
        "transaction_type": normalized_transaction_type,
    }, 200


def create_transaction(user_id, account_id, amount, transaction_type, description=None):
    validation_result, status_code = validate_transactions(
        user_id=user_id,
        account_id=account_id,
        amount=amount,
        transaction_type=transaction_type,
    )

    if status_code != 200:
        return validation_result, status_code

    account = (
        Account.query.filter_by(id=account_id, user_id=user_id)
        .with_for_update()
        .first()
    )

    if not account:
        db.session.rollback()
        return {"error": "Account Not Found"}, 404

    if (account.account_status or "").lower() != "active":
        db.session.rollback()
        return {"error": "Account is not active"}, 400

    amount = validation_result["amount"]
    transaction_type = validation_result["transaction_type"]

    try:
        current_balance = Decimal(str(account.balance))

        if transaction_type == "credit":
            account.balance = current_balance + amount
            sender_account_id = None
            receiver_account_id = account.id

        elif transaction_type == "debit":
            if current_balance < amount:
                db.session.rollback()
                return {"error": "Insufficient Balance"}, 400

            account.balance = current_balance - amount
            sender_account_id = account.id
            receiver_account_id = None
        else:
            db.session.rollback()
            return {"error": "Invalid transaction type"}, 400

        transaction = Transaction(
            sender_account_id=sender_account_id,
            receiver_account_id=receiver_account_id,
            amount=amount,
            transaction_type=transaction_type,
            transaction_status="completed",
            reference_id=f"TXN-{secrets.token_hex(12).upper()}",
            description=description,
        )

        db.session.add(transaction)
        db.session.commit()

        return {
            "message": "Transaction created successfully",
            "transaction": {
                "id": transaction.id,
                "reference_id": transaction.reference_id,
                "transaction_type": transaction.transaction_type,
                "amount": str(transaction.amount),
                "transaction_status": transaction.transaction_status,
                "balance": str(account.balance),
                "description": transaction.description,
            },
        }, 201

    except Exception:
        db.session.rollback()
        return {"error": "Transaction Failed"}, 500


def transfer_money(
    user_id, sender_account_id, receiver_account_id, amount, description=None
):

    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, ValueError, TypeError):
        return {"error": "Invalid amount"}, 400

    if not amount.is_finite() or amount <= 0:
        return {"error": "Amount must be greater than zero"}, 400

    if amount != amount.quantize(Decimal("0.01")):
        return {"error": "Amount cannot have more than two decimal places"}, 400

    if isinstance(sender_account_id, bool) or isinstance(receiver_account_id, bool):
        return {"error": "Invalid account ID"}, 400

    try:
        sender_id = int(sender_account_id)
        receiver_id = int(receiver_account_id)
    except (ValueError, TypeError, OverflowError):
        return {"error": "Invalid account ID"}, 400

    if str(sender_account_id).strip() != str(sender_id) or str(
        receiver_account_id
    ).strip() != str(receiver_id):
        return {"error": "Invalid account ID"}, 400

    if sender_id <= 0 or receiver_id <= 0:
        return {"error": "Invalid account ID"}, 400

    if sender_id == receiver_id:
        return {"error": "Sender and receiver accounts must be different"}, 400

    try:
        accounts = (
            Account.query.filter(Account.id.in_([sender_id, receiver_id]))
            .order_by(Account.id)
            .with_for_update()
            .all()
        )

        accounts_by_id = {account.id: account for account in accounts}

        sender = accounts_by_id.get(sender_id)
        receiver = accounts_by_id.get(receiver_id)

        if sender is None or receiver is None:
            db.session.rollback()
            return {"error": "Sender or receiver account not found"}, 404

        if sender.user_id != user_id:
            db.session.rollback()
            return {"error": "You cannot transfer from this account"}, 403

        if (sender.account_status or "").lower() != "active" or (
            receiver.account_status or ""
        ).lower() != "active":
            db.session.rollback()
            return {"error": "Both accounts must be active"}, 400

        if sender.currency != receiver.currency:
            db.session.rollback()
            return {"error": "Account currencies must match"}, 400

        sender_balance = Decimal(str(sender.balance))
        receiver_balance = Decimal(str(receiver.balance))

        if sender_balance < amount:
            db.session.rollback()
            return {"error": "Insufficient balance"}, 400

        max_balance = Decimal("9999999999999.99")

        if receiver_balance + amount > max_balance:
            db.session.rollback()
            return {"error": "Receiver balance limit exceeded"}, 400

        sender.balance = sender_balance - amount
        receiver.balance = receiver_balance + amount

        transaction = Transaction(
            sender_account_id=sender.id,
            receiver_account_id=receiver.id,
            amount=amount,
            transaction_type="transfer",
            transaction_status="completed",
            reference_id=f"TXN-{secrets.token_hex(12).upper()}",
            description=description,
        )

        db.session.add(transaction)
        db.session.commit()

        return {
            "message": "Transfer completed successfully",
            "transaction": {
                "id": transaction.id,
                "reference_id": transaction.reference_id,
                "sender_account_id": transaction.sender_account_id,
                "receiver_account_id": transaction.receiver_account_id,
                "amount": str(transaction.amount),
                "transaction_type": transaction.transaction_type,
                "transaction_status": transaction.transaction_status,
                "description": transaction.description,
            },
            "balances": {
                "sender": str(sender.balance),
                "receiver": str(receiver.balance),
            },
        }, 201

    except Exception:
        db.session.rollback()
        return {"error": "Transfer failed. No changes were committed."}, 500
