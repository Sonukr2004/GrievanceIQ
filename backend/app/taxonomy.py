TAXONOMY = {
    "ecommerce": {
        "Returns & Refunds": "DAMAGED_PRODUCT WRONG_PRODUCT REFUND_DELAY RETURN_REQUEST",
        "Logistics": "DELIVERY_DELAY MISSING_ORDER",
        "Payments": "PAYMENT_FAILURE DUPLICATE_CHARGE",
    },
    "banking": {
        "Transaction Support": "FAILED_TRANSFER UNAUTHORIZED_TRANSACTION ATM_FAILURE",
        "Account & Card Support": "ACCOUNT_ACCESS CARD_ISSUE",
    },
    "telecom": {
        "Technical Support": "NETWORK_ISSUE INTERNET_OUTAGE",
        "Billing": "RECHARGE_FAILURE BILLING_ISSUE",
    },
    "utilities": {
        "Service Operations": "POWER_OUTAGE SERVICE_INTERRUPTION",
        "Billing": "BILLING_ISSUE",
    },
}
LANGUAGES = {"en", "hi", "kn", "ta", "te", "hinglish"}


def categories(sector):
    return {"OTHER"} | {x for group in TAXONOMY[sector].values() for x in group.split()}
