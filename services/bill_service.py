from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import secrets

from werkzeug.security import check_password_hash

from extensions import db
from models.user import User
from models.account import Account
from models.transaction import Transaction
from models.bill_payment import BillPayment

BILLERS = {
    "electricity": {
        "nbpdcl": "North Bihar Power Distribution Co. (NBPDCL)",
        "sbpdcl": "South Bihar Power Distribution Co. (SBPDCL)",
        "tata_power_mumbai": "Tata Power - Mumbai",
        "adani_elc": "Adani Electricity - Mumbai",
        "bses_rdo": "BSES Rajdhani Power - Delhi",
        "bses_yamuna": "BSES Yamuna Power - Delhi",
        "tp_ddl": "Tata Power Delhi Distribution",
        "msedcl": "MSEDCL - Maharashtra",
        "uppcl": "UP Power Corporation (UPPCL)",
        "tangedco": "TANGEDCO - Tamil Nadu",
        "kseb": "KSEB - Kerala",
        "apspdcl": "APSPDCL - Andhra Pradesh",
        "tgspdcl": "TGSPDCL - Telangana",
        "bescom": "BESCOM - Bengaluru",
        "wbsedcl": "WBSEDCL - West Bengal",
        "gspc": "Gujarat State Power Corp (UGVCL)",
    },
    "water": {
        "djb": "Delhi Jal Board",
        "bwssm": "Municipal Corp. Water Supply - Mumbai",
        "bwssb": "Bangalore Water Supply (BWSSB)",
        "cmw": "Chennai Metro Water Supply",
        "hmws_sb": "Hyderabad Municipal Water (HMWS&SB)",
        "pmc_water": "Pune Municipal Corporation Water",
        "smc_water": "Surat Municipal Corporation Water",
        "amc_water": "Ahmedabad Municipal Water (AMWS)",
        "jnnl": "Jaipur Jal Nigam Limited (JNNL)",
        "cwsd": "Chandigarh Water Supply Dept.",
    },
    "gas": {
        "indane": "Indane Gas (IOCL)",
        "hp_gas": "HP Gas (HPCL)",
        "bharat_gas": "Bharat Gas (BPCL)",
        "mgl": "Mahanagar Gas Ltd - Mumbai",
        "igl": "Indraprastha Gas Ltd - Delhi",
        "gujarat_gas": "Gujarat Gas Ltd",
        "green_gas": "Green Gas Ltd - Rajasthan",
        "adani_total": "Adani Total Gas",
        "wbpgcl": "WBPGCL - West Bengal",
        "kerala_gas": "Kerala State Gas",
        "assam_gas": "Assam Gas Co. Ltd",
    },
    "broadband": {
        "airtel_broadband": "Airtel Xstream Fiber",
        "jio_fiber": "JioFiber",
        "act": "ACT Fibernet",
        "tata_play_fiber": "Tata Play Fiber",
        "excitel": "Excitel Broadband",
        "hathway": "Hathway Broadband",
        "bsnl_broadband": "BSNL Broadband",
        "vi_broadband": "Vi (Vodafone Idea) Broadband",
        "railtel": "RailTel Broadband",
        "genus": "Genus Data Networks",
        "you_broadband": "YOU Broadband",
    },
    "dth": {
        "tata_play": "Tata Play (formerly Tata Sky)",
        "airtel_dth": "Airtel Digital TV",
        "dish_tv": "Dish TV",
        "sun_direct": "Sun Direct",
        "dd_free_dish": "DD Free Dish",
    },
    "mobile_postpaid": {
        "airtel_postpaid": "Airtel Postpaid",
        "jio_postpaid": "Jio Postpaid",
        "vi_postpaid": "Vi Postpaid (Vodafone Idea)",
        "bsnl_postpaid": "BSNL Postpaid",
    },
    "fastag": {
        "icici_fastag": "ICICI Bank FASTag",
        "hdfc_fastag": "HDFC Bank FASTag",
        "paytm_fastag": "Paytm FASTag",
        "airtel_fastag": "Airtel Payments Bank FASTag",
        "idfc_fastag": "IDFC FIRST Bank FASTag",
        "axis_fastag": "Axis Bank FASTag",
        "kotak_fastag": "Kotak Bank FASTag",
        "iocl_fastag": "Indian Oil (Petal) FASTag",
    },
    "insurance": {
        "lic": "LIC of India",
        "sbi_life": "SBI Life Insurance",
        "hdfc_life": "HDFC Life Insurance",
        "icici_prulife": "ICICI Prudential Life",
        "tata_aia": "Tata AIA Life Insurance",
        "max_life": "Max Life Insurance",
        "bajaj_allianz_life": "Bajaj Allianz Life",
        "star_health": "Star Health Insurance",
        "hdfc_ergo": "HDFC ERGO General",
        "icici_lombard": "ICICI Lombard General",
        "care_health": "Care Health Insurance",
        "niva_bupa": "Niva Bupa Health Insurance",
    },
    "municipal_tax": {
        "mcgm": "MCGM - Mumbai Municipal Tax",
        "mcd": "Municipal Corporation of Delhi (MCD)",
        "bbmp": "BBMP - Bengaluru",
        "gcc": "Greater Chennai Corporation",
        "ghmc": "GHMC - Hyderabad",
        "pmc_tax": "Pune Municipal Corporation Tax",
        "nmc": "Nagpur Municipal Corporation",
        "amc": "Ahmedabad Municipal Corporation",
        "smc": "Surat Municipal Corporation",
        "jmc": "Jaipur Municipal Corporation",
        "kmc": "Kolkata Municipal Corporation",
        "patna_mc": "Patna Municipal Corporation",
    },
}


class BillServiceError(Exception):
    def __init__(self, message, status_code=400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def get_demo_amount(category, consumer_number):
    """
    Generate a repeatable demo amount.
    This is NOT an actual provider bill amount.
    """

    raw = f"{category}:{consumer_number}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()

    amount = 100 + (int(digest[:8], 16) % 90000) / 100

    return Decimal(str(amount)).quantize(Decimal("0.01"))


def fetch_bill(user_id, category, biller_id, consumer_number):

    if category not in BILLERS:
        raise BillServiceError("Invalid bill category.")

    biller_name = BILLERS[category].get(biller_id)

    if not biller_name:
        raise BillServiceError("Invalid biller selected.")

    consumer_number = str(consumer_number or "").strip()

    if not consumer_number or len(consumer_number) > 100:
        raise BillServiceError("Please enter a valid consumer number.")

    if len(consumer_number) < 4:
        raise BillServiceError("Consumer number must contain at least 4 characters.")

    amount = get_demo_amount(category, consumer_number)

    convenience_fee = Decimal("0.00")
    total_amount = amount + convenience_fee

    quote_token = secrets.token_urlsafe(32)

    bill = BillPayment(
        user_id=user_id,
        account_id=None,
        category=category,
        biller_id=biller_id,
        biller_name=biller_name,
        consumer_number=consumer_number,
        customer_name="Demo Customer",
        bill_period=datetime.utcnow().strftime("%B %Y"),
        due_date=(datetime.utcnow() + timedelta(days=7)).strftime("%d %b %Y"),
        amount=amount,
        convenience_fee=convenience_fee,
        total_amount=total_amount,
        quote_token=quote_token,
        status="pending",
        expires_at=datetime.utcnow() + timedelta(minutes=10),
    )

    try:
        db.session.add(bill)
        db.session.commit()

        return {
            "quote_token": quote_token,
            "bill": {
                "customer_name": bill.customer_name,
                "consumer_number": bill.consumer_number,
                "bill_period": bill.bill_period,
                "due_date": bill.due_date,
                "amount": str(bill.amount),
                "convenience_fee": str(bill.convenience_fee),
                "total_amount": str(bill.total_amount),
                "biller_name": bill.biller_name,
                "category": bill.category,
                "expires_at": bill.expires_at.isoformat(),
            },
        }

    except Exception:
        db.session.rollback()
        raise


def pay_bill(user_id, quote_token, account_id, transaction_pin):

    if not quote_token:
        raise BillServiceError("Bill quote is missing.")

    if not account_id:
        raise BillServiceError("Please select a payment account.")

    if not transaction_pin or not str(transaction_pin).isdigit():
        raise BillServiceError("Enter a valid transaction PIN.")

    if len(str(transaction_pin)) != 6:
        raise BillServiceError("Transaction PIN must contain 6 digits.")

    try:
        # Lock user row to serialize PIN attempts and payments.
        user = User.query.filter_by(id=user_id).with_for_update().first()

        if not user:
            raise BillServiceError("User not found.", 404)

        now = datetime.utcnow()

        if user.pin_locked_until and user.pin_locked_until > now:
            remaining = int((user.pin_locked_until - now).total_seconds())
            raise BillServiceError(
                f"Transaction PIN is temporarily locked. Try again in {remaining} seconds.",
                423,
            )

        if user.pin_locked_until and user.pin_locked_until <= now:
            user.pin_locked_until = None
            user.pin_failed_attempts = 0

        if not user.transaction_pin_hash:
            raise BillServiceError("Please create your transaction PIN first.")

        if not check_password_hash(user.transaction_pin_hash, str(transaction_pin)):
            user.pin_failed_attempts = (user.pin_failed_attempts or 0) + 1

            if user.pin_failed_attempts >= 5:
                user.pin_locked_until = now + timedelta(minutes=15)

            db.session.commit()

            if user.pin_locked_until:
                raise BillServiceError(
                    "Too many incorrect PIN attempts. Your PIN is locked for 15 minutes.",
                    423,
                )

            remaining = 5 - user.pin_failed_attempts

            raise BillServiceError(
                f"Incorrect transaction PIN. {remaining} attempts remaining.", 401
            )

        # Successful PIN verification.
        user.pin_failed_attempts = 0
        user.pin_locked_until = None

        # Lock quote row to prevent simultaneous duplicate payment.
        bill = (
            BillPayment.query.filter_by(user_id=user_id, quote_token=quote_token)
            .with_for_update()
            .first()
        )

        if not bill:
            raise BillServiceError("Bill quote not found.", 404)

        if bill.status != "pending":
            raise BillServiceError("This bill has already been processed.")

        if bill.expires_at <= now:
            bill.status = "expired"
            db.session.commit()
            raise BillServiceError("Bill quote expired. Please fetch the bill again.")

        # Lock account row.
        account = (
            Account.query.filter_by(id=account_id, user_id=user_id)
            .with_for_update()
            .first()
        )

        if not account:
            raise BillServiceError("Payment account not found.", 404)

        if account.account_status != "active":
            raise BillServiceError("Selected account is not active.")

        if account.currency != "INR":
            raise BillServiceError("Only INR accounts are supported.")

        total_amount = Decimal(str(bill.total_amount))
        balance = Decimal(str(account.balance))

        if balance < total_amount:
            raise BillServiceError("Insufficient account balance.")

        # Deduct money only inside this trusted backend workflow.
        account.balance = balance - total_amount
        account.last_transaction_at = now

        reference_id = f"BILL-{secrets.token_hex(10).upper()}"

        transaction = Transaction(
            sender_account_id=account.id,
            receiver_account_id=None,
            amount=total_amount,
            transaction_type="debit",
            transaction_status="completed",
            reference_id=reference_id,
            description=f"Bill payment - {bill.biller_name}",
            created_at=now,
        )

        db.session.add(transaction)
        db.session.flush()

        bill.account_id = account.id
        bill.transaction_id = transaction.id
        bill.reference_id = reference_id
        bill.status = "completed"
        bill.paid_at = now

        db.session.commit()

        return {
            "message": "Bill payment successful.",
            "payment": bill.to_dict(),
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

    except BillServiceError:
        db.session.rollback()
        raise

    except Exception:
        db.session.rollback()
        raise


def get_bill_history(user_id, limit=20):

    payments = (
        BillPayment.query.filter_by(user_id=user_id, status="completed")
        .order_by(BillPayment.paid_at.desc())
        .limit(limit)
        .all()
    )

    return [payment.to_dict() for payment in payments]
