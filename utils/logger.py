"""
Logging Configuration Module
Sets up structured logging with Loguru.
"""

import sys
from pathlib import Path
from loguru import logger


def setup_logger(
    log_level: str = "INFO",
    log_to_file: bool = True,
    log_dir: str = "logs"
):
    """
    Configure the logger for the trading bot.
    
    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR)
        log_to_file: Whether to write logs to file
        log_dir: Directory for log files
    """
    # Remove default logger
    logger.remove()
    
    # Console logging with colors
    logger.add(
        sys.stdout,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<level>{message}</level>"
        ),
        level=log_level,
        colorize=True,
    )
    
    if log_to_file:
        # Create log directory
        Path(log_dir).mkdir(exist_ok=True)
        
        # Main log file (rotated daily)
        logger.add(
            f"{log_dir}/trading_{{time:YYYY-MM-DD}}.log",
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
            level=log_level,
            rotation="00:00",  # New file at midnight
            retention="30 days",  # Keep 30 days of logs
            compression="zip",
        )
        
        # Error log (separate file for errors only)
        logger.add(
            f"{log_dir}/errors_{{time:YYYY-MM-DD}}.log",
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
            level="ERROR",
            rotation="00:00",
            retention="90 days",
            compression="zip",
        )
        
        # Trade log (separate file for trades)
        logger.add(
            f"{log_dir}/trades_{{time:YYYY-MM-DD}}.log",
            format="{time:YYYY-MM-DD HH:mm:ss} | {message}",
            level="INFO",
            rotation="00:00",
            retention="365 days",
            filter=lambda record: "trade" in record["extra"],
        )
        
    logger.info("Logger initialized")
    return logger


def log_trade(message: str):
    """Log a trade-specific message."""
    logger.bind(trade=True).info(message)
