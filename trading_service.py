import json
import logging
import time
import math
from typing import Dict, Any, Optional
from pathlib import Path

from bot import config
from bot.client import BinanceClient
from bot.enums import ExecutionMode
from bot.models import OrderRequest, OrderResponse
from bot.validators import OrderValidator
from bot.exceptions import ValidationError, TradingBotError

logger = logging.getLogger("bot.service")

class TradingService:
    """Core Trading Service managing validation, exchange info caches, precision rounding, and orders."""
    def __init__(self, client: BinanceClient):
        self.client = client
        self.exchange_info_cache: Optional[Dict[str, Any]] = None
        self._load_exchange_info_cache()

    def _load_exchange_info_cache(self):
        """Loads cached exchange information from local storage if valid, otherwise leaves it empty."""
        cache_path = Path(config.CACHE_FILE_PATH)
        if cache_path.exists():
            try:
                # Check file age
                mtime = cache_path.stat().st_mtime
                age = time.time() - mtime
                if age < config.CACHE_EXPIRY_SECONDS:
                    with open(cache_path, "r", encoding="utf-8") as f:
                        self.exchange_info_cache = json.load(f)
                    logger.debug(
                        f"Loaded exchange metadata cache from file: {cache_path} "
                        f"(Age: {int(age)}s / Max: {config.CACHE_EXPIRY_SECONDS}s)"
                    )
                    return
                else:
                    logger.debug("Local exchange info cache expired.")
            except Exception as e:
                logger.warning(f"Failed to read local exchange info cache: {e}")
        
        # Cache either does not exist or expired
        self.exchange_info_cache = None

    def _save_exchange_info_cache(self, data: Dict[str, Any]):
        """Writes exchange info data to local file cache."""
        cache_path = Path(config.CACHE_FILE_PATH)
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            logger.debug(f"Saved fresh exchange metadata cache locally to: {cache_path}")
        except Exception as e:
            logger.warning(f"Could not write exchange info to cache file: {e}")

    def fetch_exchange_info(self, force_refresh: bool = False) -> Dict[str, Any]:
        """Fetches exchangeInfo from cache or query API client, updating cache if necessary."""
        if not force_refresh and self.exchange_info_cache:
            return self.exchange_info_cache

        logger.info("Fetching fresh exchange info metadata from Binance Futures API...")
        try:
            info = self.client.request("GET", "/fapi/v1/exchangeInfo")
            if info:
                self.exchange_info_cache = info
                self._save_exchange_info_cache(info)
                return info
        except Exception as e:
            logger.warning(f"Failed to fetch live exchange metadata: {e}")
            if self.exchange_info_cache:
                logger.warning("Using stale in-memory cache as graceful fallback.")
                return self.exchange_info_cache
                
        return {"symbols": []}

    def get_symbol_metadata(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Finds symbol specific filter metadata inside the exchange info cache."""
        info = self.fetch_exchange_info()
        symbols_list = info.get("symbols", [])
        for sym_info in symbols_list:
            if sym_info.get("symbol") == symbol.upper():
                return sym_info
        return None

    def normalize_value(self, value: float, step: float) -> float:
        """Rounds a value to the nearest exact step size increment to meet Binance precision constraints."""
        if step <= 0.0:
            return value
            
        # Determine number of decimal places of step
        # Using string representation up to 8 decimals to prevent floating point inaccuracies
        step_str = f"{step:.8f}".rstrip('0')
        if '.' in step_str:
            decimals = len(step_str.split('.')[1])
        else:
            decimals = 0
            
        # Quantize value to nearest step size multiplier
        multiplier = round(value / step)
        rounded = round(multiplier * step, decimals)
        return rounded

    def normalize_order_precision(self, request: OrderRequest) -> OrderRequest:
        """Rounds request price, stop price, and quantity to symbol filter specifications."""
        metadata = self.get_symbol_metadata(request.symbol)
        if not metadata:
            # If metadata is missing, proceed without rounding (graceful degradation)
            return request

        filters = metadata.get("filters", [])
        filters_map = {f.get("filterType"): f for f in filters}

        # 1. LOT_SIZE step size rounding
        lot_size = filters_map.get("LOT_SIZE")
        if lot_size:
            step_size = float(lot_size.get("stepSize", 0.0))
            if step_size > 0:
                original_qty = request.quantity
                request.quantity = self.normalize_value(original_qty, step_size)
                if original_qty != request.quantity:
                    logger.info(
                        f"Normalized quantity for {request.symbol}: "
                        f"{original_qty} -> {request.quantity} (Step: {step_size})"
                    )

        # 2. PRICE_FILTER tick size rounding
        price_filter = filters_map.get("PRICE_FILTER")
        if price_filter:
            tick_size = float(price_filter.get("tickSize", 0.0))
            if tick_size > 0:
                if request.price is not None:
                    original_price = request.price
                    request.price = self.normalize_value(original_price, tick_size)
                    if original_price != request.price:
                        logger.info(
                            f"Normalized price for {request.symbol}: "
                            f"{original_price} -> {request.price} (Tick: {tick_size})"
                        )
                if request.stop_price is not None:
                    original_stop = request.stop_price
                    request.stop_price = self.normalize_value(original_stop, tick_size)
                    if original_stop != request.stop_price:
                        logger.info(
                            f"Normalized stop price for {request.symbol}: "
                            f"{original_stop} -> {request.stop_price} (Tick: {tick_size})"
                        )

        return request

    def place_order(self, request: OrderRequest) -> OrderResponse:
        """Validates, normalizes, and places a typed OrderRequest, returning an OrderResponse."""
        logger.info(
            f"Orchestrating Order: symbol={request.symbol} side={request.side.value} "
            f"type={request.order_type.value} quantity={request.quantity}"
        )

        # 1. Base local structure validation
        OrderValidator.validate_request_structure(request)

        # 2. Retrieve exchange info for pre-flight filters validation
        symbol_info = self.get_symbol_metadata(request.symbol)
        
        # Raise validation error if symbol is completely unsupported in cached exchange info (unless in mock/dry mode with custom test symbols)
        if not symbol_info and self.client.mode == ExecutionMode.LIVE:
            raise ValidationError(f"Symbol {request.symbol} is not actively supported on Binance Futures Testnet.")

        # 3. Precision Normalization rounding
        request = self.normalize_order_precision(request)

        # 4. Exchange Filters pre-flight checks
        OrderValidator.validate_against_exchange_filters(request, symbol_info)

        # 5. Client Request Dispatch
        payload = request.to_dict()
        
        try:
            raw_response = self.client.request(
                method="POST",
                path="/fapi/v1/order",
                params=payload,
                signed=True
            )
            
            # Map raw dictionary to strongly typed Response dataclass
            order_response = OrderResponse.from_api_response(raw_response)
            
            logger.info(
                f"Order successfully processed: status={order_response.status} "
                f"order_id={order_response.order_id} executed_qty={order_response.executed_qty}"
            )
            return order_response
            
        except TradingBotError as e:
            # Re-raise standard bot exceptions
            logger.error(f"Trading service encountered execution failure: {e.message}")
            raise
        except Exception as e:
            logger.error(f"Unexpected connection/system failure placing order: {e}")
            raise TradingBotError(f"Internal system error placing order: {e}")
