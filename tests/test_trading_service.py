import unittest

from bot.client import BinanceClient
from bot.enums import OrderSide, OrderType, ExecutionMode
from bot.exceptions import ValidationError
from bot.models import OrderRequest
from bot.trading_service import TradingService


def make_service(mode: ExecutionMode = ExecutionMode.MOCK) -> TradingService:
    """Builds a TradingService wired to a mock-mode client (no network required)."""
    service = TradingService(client=BinanceClient(mode=mode))
    # Force deterministic metadata from the mock adapter rather than any local file cache
    service.exchange_info_cache = None
    service.fetch_exchange_info(force_refresh=True)
    return service


class TestPrecisionNormalization(unittest.TestCase):
    """Unit test suite verifying step/tick quantization against exchange filters."""

    def setUp(self):
        self.service = make_service()

    def test_normalize_value_rounds_to_step(self):
        """Asserts values snap to the nearest step multiple at step precision."""
        self.assertEqual(self.service.normalize_value(0.0154, 0.001), 0.015)
        self.assertEqual(self.service.normalize_value(3456.789, 0.01), 3456.79)
        self.assertEqual(self.service.normalize_value(101.0, 0.10), 101.0)

    def test_normalize_value_zero_step_passthrough(self):
        """Asserts a non-positive step leaves the value untouched."""
        self.assertEqual(self.service.normalize_value(1.2345, 0.0), 1.2345)

    def test_order_precision_normalization_btc(self):
        """Asserts LOT_SIZE/PRICE_FILTER rounding is applied to a BTCUSDT request."""
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=0.010499,   # stepSize 0.001 -> 0.01
            price=60000.1234,    # tickSize 0.10  -> 60000.1
        )
        normalized = self.service.normalize_order_precision(req)
        self.assertEqual(normalized.quantity, 0.01)
        self.assertEqual(normalized.price, 60000.1)

    def test_unknown_symbol_passthrough(self):
        """Asserts graceful degradation: unknown symbols skip normalization."""
        req = OrderRequest(
            symbol="DOGEUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=123.456789,
        )
        normalized = self.service.normalize_order_precision(req)
        self.assertEqual(normalized.quantity, 123.456789)


class TestPlaceOrderPipeline(unittest.TestCase):
    """End-to-end pipeline tests through validation, normalization, and the mock adapter."""

    def setUp(self):
        self.service = make_service()

    def test_market_order_fills_in_mock_mode(self):
        """Asserts a valid MARKET order round-trips to a FILLED typed response."""
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=0.01,
        )
        response = self.service.place_order(req)
        self.assertEqual(response.status, "FILLED")
        self.assertEqual(response.symbol, "BTCUSDT")
        self.assertEqual(response.executed_qty, 0.01)
        self.assertGreater(response.order_id, 0)

    def test_limit_order_rests_as_new(self):
        """Asserts a valid LIMIT order returns NEW with zero executed quantity."""
        req = OrderRequest(
            symbol="ETHUSDT",
            side=OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=0.05,
            price=3456.789,
        )
        response = self.service.place_order(req)
        self.assertEqual(response.status, "NEW")
        self.assertEqual(response.executed_qty, 0.0)

    def test_min_notional_rejection_via_service(self):
        """Asserts the full pipeline rejects orders below MIN_NOTIONAL."""
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=0.001,
            price=100.0,   # notional 0.10 << 5.00 minimum
        )
        with self.assertRaises(ValidationError) as context:
            self.service.place_order(req)
        self.assertIn("notional", str(context.exception))

    def test_dry_run_validates_without_execution(self):
        """Asserts DRY_RUN mode returns the validation-only status and executes nothing."""
        service = make_service(mode=ExecutionMode.DRY_RUN)
        req = OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=0.01,
            price=60000.0,
        )
        response = service.place_order(req)
        self.assertEqual(response.status, "DRY_RUN_VALIDATED")
        self.assertEqual(response.executed_qty, 0.0)


if __name__ == "__main__":
    unittest.main()
