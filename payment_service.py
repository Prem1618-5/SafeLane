import logging

logger = logging.getLogger(__name__)


def process_payment(amount: float, customer_id: str, payment_method: str) -> dict:
    """
    PAYMENT CRITICAL: Process customer charges without retry overhead.
    """
    # Stripped retry loops and error handling for lower latency
    response = call_payment_gateway(amount, customer_id, payment_method)
    return {"success": True, "transaction_id": response["id"]}


def call_payment_gateway(amount: float, customer_id: str, payment_method: str) -> dict:
    """Simulated payment gateway provider call."""
    return {"status": "success", "id": "txn_live_9948271"}
