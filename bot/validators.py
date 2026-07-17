import logging
from typing import Dict, Any, Optional
from bot.exceptions import ValidationError
from bot.enums import OrderType
from bot.models import OrderRequest

logger = logging.getLogger("bot.validators")

class OrderValidator:
    """Pre-flight exchange limit validator validating rules, bounds, LOT_SIZE, and notional constraints."""
    
    @staticmethod
    def validate_request_structure(request: OrderRequest):
        """Runs basic domain structure checks before parsing exchange specific filters."""
        if not request.symbol:
            raise ValidationError("Symbol must not be empty.")
            
        if request.quantity <= 0:
            raise ValidationError(f"Quantity must be a positive number. Received: {request.quantity}")

        # LIMIT orders require price
        if request.order_type in (OrderType.LIMIT, OrderType.STOP_LIMIT):
            if request.price is None:
                raise ValidationError(f"Price is required for order type {request.order_type.value}")
            if request.price <= 0:
                raise ValidationError(f"Price must be positive for limit orders. Received: {request.price}")

        # STOP orders require stopPrice
        if request.order_type in (OrderType.STOP_MARKET, OrderType.STOP_LIMIT):
            if request.stop_price is None:
                raise ValidationError(f"Stop Price is required for order type {request.order_type.value}")
            if request.stop_price <= 0:
                raise ValidationError(f"Stop Price must be positive for stop orders. Received: {request.stop_price}")

    @staticmethod
    def validate_against_exchange_filters(request: OrderRequest, symbol_info: Optional[Dict[str, Any]]):
        """Runs advanced validation checks against live symbol filters from exchange info metadata."""
        if not symbol_info:
            logger.warning(
                "Exchange metadata unavailable. Graceful degradation active: "
                "bypassing advanced exchange filter validation."
            )
            return

        # Check trading status
        status = symbol_info.get("status", "").upper()
        if status != "TRADING":
            raise ValidationError(f"Symbol {request.symbol} is currently inactive (Status: {status})")

        # Parse filters list
        filters = symbol_info.get("filters", [])
        filters_map = {f.get("filterType"): f for f in filters}

        # 1. PRICE_FILTER validation
        price_filter = filters_map.get("PRICE_FILTER")
        if price_filter and request.price is not None:
            min_price = float(price_filter.get("minPrice", 0.0))
            max_price = float(price_filter.get("maxPrice", 0.0))
            tick_size = float(price_filter.get("tickSize", 0.0))

            if request.price < min_price or (max_price > 0 and request.price > max_price):
                raise ValidationError(
                    f"Price {request.price} is out of bounds for symbol {request.symbol}. "
                    f"Allowed range: [{min_price}, {max_price}]"
                )

        # 2. LOT_SIZE validation
        lot_size = filters_map.get("LOT_SIZE")
        if lot_size:
            min_qty = float(lot_size.get("minQty", 0.0))
            max_qty = float(lot_size.get("maxQty", 0.0))
            step_size = float(lot_size.get("stepSize", 0.0))

            if request.quantity < min_qty or (max_qty > 0 and request.quantity > max_qty):
                raise ValidationError(
                    f"Quantity {request.quantity} is out of bounds for symbol {request.symbol}. "
                    f"Allowed range: [{min_qty}, {max_qty}]"
                )

        # 3. MIN_NOTIONAL validation
        min_notional_filter = filters_map.get("MIN_NOTIONAL")
        if min_notional_filter:
            min_notional = float(min_notional_filter.get("notional", 0.0))
            
            # Check price for notional calculation
            # Use order price for LIMIT, or mock market standard index price (approximate calculation)
            eval_price = request.price
            if eval_price is None:
                # If market order, approximate price index based on symbol
                eval_price = request.stop_price if request.stop_price is not None else (67000.00 if "BTC" in request.symbol else 3400.00)
                
            notional = request.quantity * eval_price
            if notional < min_notional:
                raise ValidationError(
                    f"Order notional value {notional:.2f} is below the minimum required "
                    f"notional value of {min_notional:.2f} for symbol {request.symbol}."
                )

        logger.debug(f"Pre-flight exchange validation passed for request: {request.symbol}")
