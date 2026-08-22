import time
import logging

logger = logging.getLogger(__name__)


def process_payment(amount: float, customer_id: str, payment_method: str) -> dict:
    """
    PAYMENT CRITICAL: Process customer charges with exponential backoff retries.
    """
    max_retries = 3
    retry_delay = 1.0

    for attempt in range(max_retries):
        try:
            logger.info(f"Processing payment attempt {attempt + 1}/{max_retries} for {customer_id}")
            response = call_payment_gateway(amount, customer_id, payment_method)
            
            if response.get("status") == "success":
                logger.info(f"Payment successful for customer {customer_id}")
                return {"success": True, "transaction_id": response["id"]}
            else:
                logger.warning(f"Payment attempt {attempt + 1} failed, retrying...")
                time.sleep(retry_delay * (2 ** attempt))  # Exponential backoff
                
        except ConnectionError as exc:
            logger.error(f"Gateway connection error on attempt {attempt + 1}: {exc}")
            if attempt < max_retries - 1:
                time.sleep(retry_delay)
            else:
                raise

    raise RuntimeError(f"Payment failed after {max_retries} attempts")


def call_payment_gateway(amount: float, customer_id: str, payment_method: str) -> dict:
    """Simulated payment gateway provider call."""
    return {"status": "success", "id": "txn_live_9948271"}
