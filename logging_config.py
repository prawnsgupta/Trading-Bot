import os
import re
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from bot import config

class CredentialMaskingFormatter(logging.Formatter):
    """Custom logging Formatter that identifies and masks sensitive credentials in log strings."""
    def __init__(self, fmt: str, datefmt: str = None):
        super().__init__(fmt, datefmt)
        # Regex patterns to find potential sensitive credentials
        self.patterns = []
        if config.API_KEY:
            self.patterns.append((re.escape(config.API_KEY), config.mask_credential(config.API_KEY)))
        if config.API_SECRET:
            # Mask the secret completely
            self.patterns.append((re.escape(config.API_SECRET), "SECRET_KEY_MASKED"))
        
        # Match signatures (hex string typically 64 chars)
        self.signature_regex = re.compile(r"signature=[a-fA-F0-9]{64}")
        # Match API headers
        self.header_regex = re.compile(r"X-MBX-APIKEY':\s*'[^']+'")

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        
        # Mask exact key/secret occurrences
        for raw, masked in self.patterns:
            formatted = formatted.replace(raw, masked)
            
        # Mask signature parameter values
        formatted = self.signature_regex.sub("signature=SIGNATURE_MASKED", formatted)
        
        # Mask header keys
        formatted = self.header_regex.sub("X-MBX-APIKEY': 'HEADER_KEY_MASKED'", formatted)
        
        return formatted

def setup_logging():
    """Configures the logging system with RotatingFileHandler and custom formatting."""
    log_dir = Path(config.LOG_FILE_PATH).parent
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        print(f"Warning: Could not create logs directory {log_dir}: {e}")

    # Root logger level set to DEBUG to capture detailed REST exchanges
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)
    
    # Remove existing handlers to avoid double logging
    logger.handlers.clear()

    # Formatter strings
    # For file: structured including request telemetries
    file_fmt = "[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s"
    
    # Rotating File Handler - 5MB max file size, 5 backup copies
    file_handler = RotatingFileHandler(
        filename=config.LOG_FILE_PATH,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(CredentialMaskingFormatter(file_fmt, datefmt="%Y-%m-%d %H:%M:%S"))
    logger.addHandler(file_handler)

    # Console Handler for clean user interface feedback
    console_fmt = "[%(levelname)s] %(message)s"
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(CredentialMaskingFormatter(console_fmt, datefmt="%H:%M:%S"))
    logger.addHandler(console_handler)

    # Disable spammy logging from third party libraries
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    
    logging.info(f"Logging initialized. Writing detailed rotating logs to: {config.LOG_FILE_PATH}")
