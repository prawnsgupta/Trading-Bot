class TradingBotError(Exception):
    """Base exception for all trading bot errors."""
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message

class ValidationError(TradingBotError):
    """Exception raised when input parameter validation fails locally."""
    pass

class APIConnectionError(TradingBotError):
    """Exception raised for network failure, host unreachable, or request timeouts."""
    pass

class BinanceAPIError(TradingBotError):
    """Exception raised when the Binance API returns a non-success code or payload error."""
    def __init__(self, message: str, status_code: int, error_code: int = 0):
        super().__init__(f"Binance API Error (HTTP {status_code}) [Code {error_code}]: {message}")
        self.status_code = status_code
        self.error_code = error_code
        self.raw_message = message

class AuthenticationError(BinanceAPIError):
    """Exception raised when credentials, signatures, or keys are invalid (Binance code -2015)."""
    pass

class RateLimitError(BinanceAPIError):
    """Exception raised when client receives HTTP 429 or IP rate limits restrictions."""
    pass
