import unittest
from bot.client import BinanceClient
from bot.enums import ExecutionMode
from bot.exceptions import RateLimitError, AuthenticationError, APIConnectionError

class TestBinanceClient(unittest.TestCase):
    """Unit test suite verifying signature signing and mock adapters capabilities."""

    def test_signature_generation(self):
        """Asserts signature hashing yields appropriate length strings."""
        client = BinanceClient(mode=ExecutionMode.MOCK)
        # Signature of an empty or standard query string should be a valid string
        sig = client._generate_signature("symbol=BTCUSDT&side=BUY")
        self.assertIsNotNone(sig)
        self.assertTrue(len(sig) > 0)

    def test_mock_client_response_keys(self):
        """Asserts that the mock response is schema-aligned with real Binance response bodies."""
        client = BinanceClient(mode=ExecutionMode.MOCK)
        payload = {"symbol": "BTCUSDT", "side": "BUY", "type": "MARKET", "quantity": 0.05}
        
        response = client.request("POST", "/fapi/v1/order", payload, signed=True)
        
        self.assertIn("orderId", response)
        self.assertIn("symbol", response)
        self.assertIn("status", response)
        self.assertEqual(response["symbol"], "BTCUSDT")
        self.assertEqual(response["side"], "BUY")

    def test_mock_insufficient_balance_injection(self):
        """Verifies simulated client rejects balance insufficiencies gracefully."""
        client = BinanceClient(mode=ExecutionMode.MOCK, mock_failure="insufficient_balance")
        payload = {"symbol": "BTCUSDT", "side": "BUY", "type": "MARKET", "quantity": 100.0}
        
        with self.assertRaises(Exception) as context:
            client.request("POST", "/fapi/v1/order", payload, signed=True)
        self.assertIn("insufficient balance", str(context.exception).lower())

    def test_mock_rate_limiting_injection(self):
        """Verifies custom RateLimitError exceptions are raised when rate limit code triggers."""
        client = BinanceClient(mode=ExecutionMode.MOCK, mock_failure="rate_limit")
        payload = {"symbol": "BTCUSDT", "side": "BUY", "type": "MARKET", "quantity": 0.05}
        
        with self.assertRaises(RateLimitError):
            client.request("POST", "/fapi/v1/order", payload, signed=True)

    def test_mock_timeout_injection(self):
        """Verifies mock timeout triggers network exception triggers."""
        client = BinanceClient(mode=ExecutionMode.MOCK, mock_failure="timeout")
        payload = {"symbol": "BTCUSDT", "side": "BUY", "type": "MARKET", "quantity": 0.05}
        
        with self.assertRaises(APIConnectionError):
            client.request("POST", "/fapi/v1/order", payload, signed=True)

if __name__ == "__main__":
    unittest.main()
