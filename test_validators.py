import unittest
from bot.enums import OrderSide, OrderType
from bot.models import OrderRequest
from bot.validators import OrderValidator
from bot.exceptions import ValidationError

class TestOrderValidator(unittest.TestCase):
    """Unit test suite verifying boundaries and structural pre-flight validations."""

    def test_valid_market_request(self):
        """Asserts that a standard valid MARKET order request passes basic structure checks."""
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=0.01
        )
        try:
            OrderValidator.validate_request_structure(req)
        except ValidationError:
            self.fail("validate_request_structure raised ValidationError unexpectedly on valid request.")

    def test_missing_price_for_limit(self):
        """Asserts that a LIMIT request missing the price raises a ValidationError."""
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=0.01,
            price=None  # Missing price
        )
        with self.assertRaises(ValidationError) as context:
            OrderValidator.validate_request_structure(req)
        self.assertIn("Price is required for order type LIMIT", str(context.exception))

    def test_negative_quantity(self):
        """Asserts that zero or negative quantities are rejected immediately."""
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=-0.1
        )
        with self.assertRaises(ValidationError) as context:
            OrderValidator.validate_request_structure(req)
        self.assertIn("Quantity must be a positive number", str(context.exception))

    def test_exchange_filter_bounds_rejection(self):
        """Asserts that exchange limits check triggers rejects for out-of-bounds parameters."""
        symbol_info = {
            "status": "TRADING",
            "filters": [
                {"filterType": "LOT_SIZE", "minQty": "0.01", "maxQty": "100.00", "stepSize": "0.01"}
            ]
        }
        
        # Test quantity below minQty
        req_below = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=0.005
        )
        with self.assertRaises(ValidationError) as context:
            OrderValidator.validate_against_exchange_filters(req_below, symbol_info)
        self.assertIn("Quantity 0.005 is out of bounds", str(context.exception))

    def test_inactive_symbol_rejection(self):
        """Asserts that orders placed against an inactive exchange symbol are rejected."""
        symbol_info = {
            "status": "BREAK",  # Inactive symbol
            "filters": []
        }
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=0.05
        )
        with self.assertRaises(ValidationError) as context:
            OrderValidator.validate_against_exchange_filters(req, symbol_info)
        self.assertIn("is currently inactive", str(context.exception))

if __name__ == "__main__":
    unittest.main()
