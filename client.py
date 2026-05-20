import hmac
import hashlib
import time
import uuid
import logging
import requests
from typing import Dict, Any, Optional
from urllib.parse import urlencode

from bot import config
from bot.enums import ExecutionMode
from bot.exceptions import (
    APIConnectionError,
    BinanceAPIError,
    AuthenticationError,
    RateLimitError,
    ValidationError
)

logger = logging.getLogger("bot.client")

class BinanceClient:
    """Enterprise REST client for Binance Futures API with Session reuse, signing, and resilience."""
    def __init__(self, mode: ExecutionMode = ExecutionMode.MOCK, mock_failure: Optional[str] = None):
        self.mode = mode
        self.mock_failure = mock_failure
        self.session = requests.Session()
        
        # Configure the Session headers and configuration
        self.session.headers.update(config.DEFAULT_HEADERS)
        if config.API_KEY:
            self.session.headers.update({"X-MBX-APIKEY": config.API_KEY})

    def _generate_signature(self, query_string: str) -> str:
        """Calculates HMAC-SHA256 cryptographically secure signature of query parameters."""
        if not config.API_SECRET:
            # Under dry-run/mock this is fine, but live execution will raise ValidationError
            return "MOCK_SIGNATURE_5f4e2"
        return hmac.new(
            config.API_SECRET.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

    def _execute_request_with_retry(
        self,
        method: str,
        path: str,
        params: Dict[str, Any],
        signed: bool = False,
        request_id: str = ""
    ) -> Dict[str, Any]:
        """Executes actual HTTP requests utilizing exponential backoff retry logic for transient errors."""
        url = f"{config.BASE_URL}{path}"
        
        # Prepare parameters and handle signing
        request_params = params.copy()
        if signed:
            request_params["timestamp"] = int(time.time() * 1000)
            request_params["recvWindow"] = config.RECV_WINDOW
            query_str = urlencode(request_params)
            signature = self._generate_signature(query_str)
            query_str_with_sig = f"{query_str}&signature={signature}"
        else:
            query_str_with_sig = urlencode(request_params)

        final_url = f"{url}?{query_str_with_sig}"
        
        # Resilience Settings
        max_retries = 3
        backoff_factor = 2.0
        
        for attempt in range(1, max_retries + 1):
            start_time = time.perf_counter()
            try:
                logger.debug(
                    f"Sending Request ID {request_id}: {method} {url} | Attempt={attempt} "
                    f"| Signed={signed}"
                )
                
                response = self.session.request(
                    method=method,
                    url=final_url,
                    timeout=config.REQUEST_TIMEOUT
                )
                
                latency_ms = int((time.perf_counter() - start_time) * 1000)
                logger.info(
                    f"Response received: request_id={request_id} mode={self.mode.value} "
                    f"status_code={response.status_code} latency_ms={latency_ms}"
                )

                # Process status codes
                if response.status_code == 200:
                    return response.json()
                
                # Check for rate limiting status (HTTP 429)
                elif response.status_code == 429:
                    raise RateLimitError(
                        "Rate limit exceeded or IP temporary ban.",
                        status_code=429,
                        error_code=-1003
                    )
                
                # Handle standard Binance API Rejects
                elif 400 <= response.status_code < 500:
                    try:
                        err_payload = response.json()
                        err_msg = err_payload.get("msg", "Unknown error payload")
                        err_code = err_payload.get("code", 0)
                    except Exception:
                        err_msg = response.text
                        err_code = 0
                    
                    if err_code == -2015:
                        raise AuthenticationError(err_msg, status_code=response.status_code, error_code=err_code)
                    raise BinanceAPIError(err_msg, status_code=response.status_code, error_code=err_code)
                
                # Handle 5xx errors as transient retryable failures
                elif response.status_code >= 500:
                    if attempt == max_retries:
                        raise BinanceAPIError(
                            f"Server Error: {response.text}",
                            status_code=response.status_code
                        )
                    logger.warning(
                        f"Transient server error (HTTP {response.status_code}). "
                        f"Retrying in {backoff_factor ** attempt}s..."
                    )
                    time.sleep(backoff_factor ** attempt)
                    continue

            except requests.exceptions.Timeout as e:
                latency_ms = int((time.perf_counter() - start_time) * 1000)
                logger.warning(
                    f"Timeout observed: request_id={request_id} latency_ms={latency_ms}. "
                    f"Attempt {attempt}/{max_retries}"
                )
                if attempt == max_retries:
                    raise APIConnectionError(f"Request timeout exceeded: {e}")
                time.sleep(backoff_factor ** attempt)
                
            except requests.exceptions.RequestException as e:
                latency_ms = int((time.perf_counter() - start_time) * 1000)
                logger.warning(
                    f"Connection failure: request_id={request_id} error={e}. "
                    f"Attempt {attempt}/{max_retries}"
                )
                if attempt == max_retries:
                    raise APIConnectionError(f"Network connection dropped: {e}")
                time.sleep(backoff_factor ** attempt)
                
        raise APIConnectionError("Max retries exceeded with unresolved network conditions.")

    def _simulate_mock_response(
        self,
        method: str,
        path: str,
        params: Dict[str, Any],
        request_id: str
    ) -> Dict[str, Any]:
        """Intercepts requests and simulates deterministic, schema-aligned responses or failure injections."""
        # Simulated Network Latency (mimics real trading environment latency)
        latency_ms = 85
        time.sleep(latency_ms / 1000.0)
        
        logger.info(
            f"Mock Interceptor: request_id={request_id} mode={self.mode.value} "
            f"endpoint={path} latency_ms={latency_ms}"
        )

        # Handle Mock Failure Injections
        if self.mock_failure:
            logger.warning(f"Injecting mock failure: {self.mock_failure} (request_id={request_id})")
            
            if self.mock_failure == "timeout":
                # Simulate latency and raise a connection timeout
                time.sleep(1.0)
                raise APIConnectionError("Mock failure: Simulated connection timeout.")
                
            elif self.mock_failure == "rate_limit":
                raise RateLimitError(
                    "Mock failure: Too many requests (Rate limited).",
                    status_code=429,
                    error_code=-1003
                )
                
            elif self.mock_failure == "insufficient_balance":
                raise BinanceAPIError(
                    "Account has insufficient balance for requested action.",
                    status_code=400,
                    error_code=-2010
                )
                
            elif self.mock_failure == "bad_auth":
                raise AuthenticationError(
                    "Invalid API-key, IP, or key-permissions.",
                    status_code=401,
                    error_code=-2015
                )
                
            else:
                raise ValidationError(f"Unknown mock failure simulation: {self.mock_failure}")

        # Routing mock logic
        if "/fapi/v1/ping" in path:
            return {}
            
        elif "/fapi/v1/time" in path:
            return {"serverTime": int(time.time() * 1000)}
            
        elif "/fapi/v1/exchangeInfo" in path:
            # Minimal cached information structure mimicking exchange filters for BTC and ETH
            return {
                "serverTime": int(time.time() * 1000),
                "symbols": [
                    {
                        "symbol": "BTCUSDT",
                        "status": "TRADING",
                        "baseAsset": "BTC",
                        "quoteAsset": "USDT",
                        "pricePrecision": 2,
                        "quantityPrecision": 3,
                        "filters": [
                            {"filterType": "PRICE_FILTER", "minPrice": "0.01", "maxPrice": "1000000.00", "tickSize": "0.10"},
                            {"filterType": "LOT_SIZE", "minQty": "0.001", "maxQty": "1000.00", "stepSize": "0.001"},
                            {"filterType": "MIN_NOTIONAL", "notional": "5.00"}
                        ]
                    },
                    {
                        "symbol": "ETHUSDT",
                        "status": "TRADING",
                        "baseAsset": "ETH",
                        "quoteAsset": "USDT",
                        "pricePrecision": 2,
                        "quantityPrecision": 2,
                        "filters": [
                            {"filterType": "PRICE_FILTER", "minPrice": "0.01", "maxPrice": "1000000.00", "tickSize": "0.01"},
                            {"filterType": "LOT_SIZE", "minQty": "0.01", "maxQty": "10000.00", "stepSize": "0.01"},
                            {"filterType": "MIN_NOTIONAL", "notional": "5.00"}
                        ]
                    }
                ]
            }
            
        elif "/fapi/v1/order" in path:
            if method == "POST":
                # Simulates Order Placement payload returned by Binance Futures API
                symbol = params.get("symbol", "BTCUSDT")
                side = params.get("side", "BUY")
                order_type = params.get("type", "MARKET")
                qty = float(params.get("quantity", "0.001"))
                price = float(params.get("price", "0.00"))
                stop_price = float(params.get("stopPrice", "0.00"))
                client_id = params.get("newClientOrderId", f"mock_cli_{uuid.uuid4().hex[:12]}")

                # Determine average execution price
                if order_type == "MARKET":
                    avg_price = 67500.00 if "BTC" in symbol else 3450.00
                else:
                    avg_price = price

                # Mock status
                status = "FILLED" if order_type == "MARKET" else "NEW"

                return {
                    "orderId": int(uuid.uuid4().int >> 96),
                    "symbol": symbol,
                    "status": status,
                    "clientOrderId": client_id,
                    "price": f"{price:.2f}",
                    "avgPrice": f"{avg_price:.2f}",
                    "origQty": f"{qty}",
                    "executedQty": f"{qty}" if status == "FILLED" else "0.00",
                    "cumQty": f"{qty}" if status == "FILLED" else "0.00",
                    "cumQuote": f"{qty * avg_price:.2f}" if status == "FILLED" else "0.00",
                    "timeInForce": params.get("timeInForce", "GTC"),
                    "type": order_type,
                    "reduceOnly": False,
                    "closePosition": False,
                    "side": side,
                    "positionSide": "BOTH",
                    "stopPrice": f"{stop_price:.2f}",
                    "workingType": "CONTRACT_PRICE",
                    "priceProtect": False,
                    "origType": order_type,
                    "updateTime": int(time.time() * 1000)
                }
            
        raise BinanceAPIError(f"Mock endpoint not found: {path}", status_code=404, error_code=-1000)

    def request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        signed: bool = False
    ) -> Dict[str, Any]:
        """Central entrypoint routing requests to either LIVE, MOCK, or DRY_RUN executors."""
        request_id = uuid.uuid4().hex[:8]
        req_params = params or {}

        # Log pre-flight payload info
        masked_params = req_params.copy()
        if "signature" in masked_params:
            masked_params["signature"] = "SIGNATURE_MASKED"
            
        logger.debug(
            f"Pre-flight dispatch: request_id={request_id} mode={self.mode.value} "
            f"method={method} path={path} params={masked_params}"
        )

        # 1. DRY_RUN Execution Path
        if self.mode == ExecutionMode.DRY_RUN:
            # Simulate parameter compilation & signing
            dummy_params = req_params.copy()
            if signed:
                dummy_params["timestamp"] = int(time.time() * 1000)
                dummy_params["recvWindow"] = config.RECV_WINDOW
                query_str = urlencode(dummy_params)
                signature = self._generate_signature(query_str)
                dummy_params["signature"] = signature
            
            logger.info(
                f"DRY_RUN Bypassed Network: request_id={request_id} url={config.BASE_URL}{path} "
                f"headers={self.session.headers} signed_payload={dummy_params}"
            )
            
            # If requesting order placement, return valid dry response
            if "/fapi/v1/order" in path and method == "POST":
                return {
                    "orderId": 999999,
                    "symbol": req_params.get("symbol", "DRYUSDT"),
                    "status": "DRY_RUN_VALIDATED",
                    "clientOrderId": req_params.get("newClientOrderId", "dry_run_id"),
                    "price": req_params.get("price", "0.00"),
                    "avgPrice": req_params.get("price", "0.00"),
                    "origQty": req_params.get("quantity", "0.0"),
                    "executedQty": "0.00",
                    "cumQty": "0.00",
                    "side": req_params.get("side", "BUY"),
                    "type": req_params.get("type", "MARKET"),
                    "updateTime": int(time.time() * 1000)
                }
            elif "/exchangeInfo" in path:
                # Return standard mocked exchange info so dry run validation pipelines work
                return self._simulate_mock_response(method, path, req_params, request_id)
            return {}

        # 2. MOCK Execution Path
        elif self.mode == ExecutionMode.MOCK:
            return self._simulate_mock_response(method, path, req_params, request_id)

        # 3. LIVE Execution Path
        elif self.mode == ExecutionMode.LIVE:
            if not config.API_KEY or not config.API_SECRET:
                raise ValidationError("Live mode execution requires BINANCE_API_KEY and BINANCE_API_SECRET set in .env")
            return self._execute_request_with_retry(method, path, req_params, signed, request_id)

        raise ValidationError(f"Invalid execution mode configured: {self.mode}")
