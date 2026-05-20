import os
from pathlib import Path
from dotenv import load_dotenv

# Base paths
ROOT_DIR = Path(__file__).resolve().parent.parent
dotenv_path = ROOT_DIR / ".env"

# Load environmental variables
if dotenv_path.exists():
    load_dotenv(dotenv_path=dotenv_path)
else:
    load_dotenv()

# Centralized Configurations
BASE_URL = os.getenv("BINANCE_BASE_URL", "https://testnet.binancefuture.com")
API_KEY = os.getenv("BINANCE_API_KEY", "")
API_SECRET = os.getenv("BINANCE_API_SECRET", "")

# Operational Configuration
DEFAULT_EXECUTION_MODE = os.getenv("DEFAULT_EXECUTION_MODE", "MOCK").upper()
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "10"))
RECV_WINDOW = int(os.getenv("RECV_WINDOW_MILLISECONDS", "5000"))
CACHE_EXPIRY_SECONDS = int(os.getenv("EXCHANGE_INFO_CACHE_EXPIRY_SECONDS", "86400"))

# File and Directory Settings
CACHE_FILE_PATH = ROOT_DIR / "exchange_info_cache.json"
LOG_DIR = ROOT_DIR / "logs"
LOG_FILE_PATH = LOG_DIR / "trading_bot.log"

# Default Request Headers
DEFAULT_HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded",
    "User-Agent": "binance-futures-trading-bot/1.0.0"
}

def mask_credential(val: str, show_chars: int = 4) -> str:
    """Masks secret values to prevent logging credentials."""
    if not val:
        return "NOT_CONFIGURED"
    if len(val) <= show_chars:
        return "****"
    return f"{val[:show_chars]}********"

def print_configuration_summary():
    """Prints a non-sensitive summary of loaded configurations."""
    print("=== Configuration Summary ===")
    print(f"Base URL: {BASE_URL}")
    print(f"API Key:  {mask_credential(API_KEY)}")
    print(f"API Secret: {mask_credential(API_SECRET)}")
    print(f"Default Execution Mode: {DEFAULT_EXECUTION_MODE}")
    print(f"Request Timeout: {REQUEST_TIMEOUT}s")
    print(f"Receive Window: {RECV_WINDOW}ms")
    print(f"Cache Expiry: {CACHE_EXPIRY_SECONDS}s")
    print(f"Logs Path: {LOG_FILE_PATH}")
    print("=============================")
