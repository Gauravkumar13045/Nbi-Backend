import os
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

NXTBYTES_BASE_URL = "https://api.plans.nxtbytes.com/v1"


class RechargeServiceError(Exception):
    def __init__(self, message, status_code=502):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def get_recharge_plans(operator, circle=None):
    allowed_operators = {"jio", "airtel", "vi", "bsnl"}
    if not isinstance(operator, str):
        raise ValueError("A mobile operator is required.")

    operator = operator.strip().lower()

    if operator not in allowed_operators:
        raise ValueError("Invalid mobile operator")

    params = {"operator": operator}

    if circle is not None:
        if not isinstance(circle, str) or not circle.strip():
            raise ValueError("Invalid telecom circle.")
        params["circle"] = circle.strip()

    api_key = os.getenv("NXTBYTES_API_KEY")
    if not api_key:
        raise RechargeServiceError(
            "NxtBytes API key is not configured on the server.", 503
        )

    url = f"{NXTBYTES_BASE_URL}/plans?{urlencode(params)}"
    request = Request(url, headers={"X-API-KEY": api_key})

    try:
        with urlopen(request, timeout=15) as response:
            response_body = response.read()
    except TimeoutError as error:
        raise RechargeServiceError(
            "NxtBytes did not respond in time. Please try again.", 504
        ) from error
    except HTTPError as error:
        if error.code == 429:
            raise RechargeServiceError(
                "The NxtBytes plan service is temporarily rate-limited. Please try again later.",
                503,
            ) from error
        raise RechargeServiceError(
            "NxtBytes could not provide recharge plans.", 502
        ) from error
    except URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise RechargeServiceError(
                "NxtBytes did not respond in time. Please try again.", 504
            ) from error
        raise RechargeServiceError(
            "Unable to connect to NxtBytes. Please try again.", 502
        ) from error

    try:
        result = json.loads(response_body)
    except ValueError as error:
        raise RechargeServiceError(
            "NxtBytes returned an invalid response.", 502
        ) from error

    if not isinstance(result, dict) or result.get("success") is not True:
        errors = result.get("errors", []) if isinstance(result, dict) else []
        first_error = errors[0] if isinstance(errors, list) and errors else {}
        message = (
            first_error.get("message")
            if isinstance(first_error, dict)
            else None
        )
        raise RechargeServiceError(
            message or "NxtBytes could not provide recharge plans.", 502
        )

    plans = result.get("data")
    if not isinstance(plans, list):
        raise RechargeServiceError(
            "NxtBytes returned an invalid plans list.", 502
        )

    return plans
