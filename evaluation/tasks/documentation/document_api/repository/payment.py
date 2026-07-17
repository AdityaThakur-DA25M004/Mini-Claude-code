class PaymentProcessor:
    """Manages payment transactions, refunds, and status checks.

    This class encapsulates the logic for interacting with a payment gateway
    to process payments, issue refunds, and retrieve transaction statuses. It
    maintains an in-memory ledger of all processed transactions.

    Attributes:
        api_key (str): The API key used for authenticating with the payment service.
        sandbox (bool): If True, operations are performed in a sandbox environment;
            otherwise, they use live credentials. Defaults to False.
        _transactions (dict): An internal dictionary storing transaction records,
            keyed by transaction ID.
    """

    def __init__(self, api_key: str, sandbox: bool = False) -> None:
        """Initializes the PaymentProcessor with necessary credentials and settings.

        Args:
            api_key (str): The API key required for payment service authentication.
            sandbox (bool, optional): Determines if the processor should run in
                sandbox mode. Defaults to False.

        Returns:
            None
        """
        self.api_key = api_key
        self.sandbox = sandbox
        self._transactions = {}

    def process_payment(self, amount: float, currency: str, card_token: str) -> dict:
        """Processes a payment transaction using a provided card token.

        Validates the payment amount and simulates processing the transaction. A unique
        transaction ID is generated and stored internally upon successful simulation.

        Args:
            amount (float): The monetary amount to be charged. Must be positive.
            currency (str): The three-letter currency code (e.g., 'USD').
            card_token (str): The token representing the customer's payment card details.

        Returns:
            dict: A dictionary confirming the transaction, containing:
                - transaction_id: The unique identifier assigned to the transaction.
                - status: The simulated status of the transaction (e.g., 'success').

        Raises:
            ValueError: If the provided amount is zero or negative.
        """
        if amount <= 0:
            raise ValueError("Amount must be positive")
        tx_id = f"tx_{len(self._transactions)+1}"
        self._transactions[tx_id] = {"amount": amount, "currency": currency, "status": "completed"}
        return {"transaction_id": tx_id, "status": "success"}

    def refund(self, transaction_id: str, amount: float) -> dict:
        """Processes a refund for a previously completed transaction.

        Checks if the specified transaction ID exists and simulates issuing a partial or full refund.

        Args:
            transaction_id (str): The unique ID of the transaction to be refunded.
            amount (float): The amount to refund. Must be non-negative.

        Returns:
            dict: A dictionary confirming the refund, containing:
                - transaction_id: The ID of the transaction that was refunded.
                - refunded: The actual amount successfully processed as a refund.

        Raises:
            KeyError: If the provided transaction_id does not match any recorded transaction.
        """
        if transaction_id not in self._transactions:
            raise KeyError(f"Transaction {transaction_id} not found")
        return {"transaction_id": transaction_id, "refunded": amount}

    def get_transaction_status(self, transaction_id: str) -> str:
        """Retrieves the current status of a recorded transaction.

        Looks up the transaction by its ID and returns its operational status.

        Args:
            transaction_id (str): The unique ID of the transaction to check.

        Returns:
            str: The current status of the transaction (e.g., 'completed', 'failed').

        Raises:
            KeyError: If no record is found for the given transaction_id.
        """
        if transaction_id not in self._transactions:
            raise KeyError(f"Transaction {transaction_id} not found")
        return self._transactions[transaction_id]["status"]