"""
Indicator Engine Module
Calculates technical indicators from market data.
"""

from typing import Dict, Optional
import numpy as np
import pandas as pd
from loguru import logger

# Try to import TA-Lib, fall back to 'ta' library if not available
try:
    import talib
    USE_TALIB = True
except ImportError:
    import ta
    USE_TALIB = False
    logger.warning("TA-Lib not found, using 'ta' library as fallback")


class IndicatorEngine:
    """
    Technical indicator calculator.
    Computes VWAP, EMA, RSI, ATR, and volume averages.
    """
    
    def __init__(self, config: dict):
        self.config = config.get("indicators", {})
        self._cache: Dict[str, pd.DataFrame] = {}
        
    def calculate_all(self, df: pd.DataFrame, symbol: str) -> pd.DataFrame:
        """
        Calculate all enabled indicators for a symbol.
        
        Args:
            df: DataFrame with OHLCV data
            symbol: Stock symbol
            
        Returns:
            DataFrame with indicator columns added
        """
        if df.empty or len(df) < 2:
            return df
            
        df = df.copy()
        
        # VWAP
        if self.config.get("vwap", {}).get("enabled", True):
            df = self._calculate_vwap(df)
            
        # EMA
        if self.config.get("ema", {}).get("enabled", True):
            periods = self.config.get("ema", {}).get("periods", [9, 21, 50])
            df = self._calculate_ema(df, periods)
            
        # RSI
        if self.config.get("rsi", {}).get("enabled", True):
            period = self.config.get("rsi", {}).get("period", 14)
            df = self._calculate_rsi(df, period)
            
        # ATR
        if self.config.get("atr", {}).get("enabled", True):
            period = self.config.get("atr", {}).get("period", 14)
            df = self._calculate_atr(df, period)
            
        # Volume Average
        if self.config.get("volume", {}).get("enabled", True):
            period = self.config.get("volume", {}).get("average_period", 20)
            df = self._calculate_volume_avg(df, period)
        
        # Bollinger Bands (for mean reversion)
        if self.config.get("bollinger", {}).get("enabled", True):
            bb_period = self.config.get("bollinger", {}).get("period", 20)
            bb_std = self.config.get("bollinger", {}).get("std", 2.0)
            df = self._calculate_bollinger_bands(df, bb_period, bb_std)
            
        self._cache[symbol] = df
        return df
        
    def _calculate_vwap(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate VWAP (Volume Weighted Average Price)."""
        # If VWAP already exists from data feed, use it
        if "vwap" in df.columns:
            return df
            
        # Calculate manually
        typical_price = (df["high"] + df["low"] + df["close"]) / 3
        df["vwap"] = (typical_price * df["volume"]).cumsum() / df["volume"].cumsum()
        return df
        
    def _calculate_ema(self, df: pd.DataFrame, periods: list) -> pd.DataFrame:
        """Calculate Exponential Moving Averages."""
        for period in periods:
            col_name = f"ema_{period}"
            if USE_TALIB:
                df[col_name] = talib.EMA(df["close"].values, timeperiod=period)
            else:
                df[col_name] = df["close"].ewm(span=period, adjust=False).mean()
        return df
        
    def _calculate_rsi(self, df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
        """Calculate Relative Strength Index."""
        if USE_TALIB:
            df["rsi"] = talib.RSI(df["close"].values, timeperiod=period)
        else:
            delta = df["close"].diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
            rs = gain / loss
            df["rsi"] = 100 - (100 / (1 + rs))
        return df
        
    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
        """Calculate Average True Range."""
        if USE_TALIB:
            df["atr"] = talib.ATR(
                df["high"].values,
                df["low"].values,
                df["close"].values,
                timeperiod=period
            )
        else:
            high_low = df["high"] - df["low"]
            high_close = np.abs(df["high"] - df["close"].shift())
            low_close = np.abs(df["low"] - df["close"].shift())
            true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
            df["atr"] = true_range.rolling(window=period).mean()
        return df
        
    def _calculate_volume_avg(self, df: pd.DataFrame, period: int = 20) -> pd.DataFrame:
        """Calculate volume moving average and ratio."""
        df["volume_avg"] = df["volume"].rolling(window=period).mean()
        df["volume_ratio"] = df["volume"] / df["volume_avg"]
        return df
    
    def _calculate_bollinger_bands(self, df: pd.DataFrame, period: int = 20, std: float = 2.0) -> pd.DataFrame:
        """Calculate Bollinger Bands for mean reversion strategy."""
        if USE_TALIB:
            df["bb_upper"], df["bb_middle"], df["bb_lower"] = talib.BBANDS(
                df["close"].values,
                timeperiod=period,
                nbdevup=std,
                nbdevdn=std,
                matype=0  # Simple Moving Average
            )
        else:
            df["bb_middle"] = df["close"].rolling(window=period).mean()
            rolling_std = df["close"].rolling(window=period).std()
            df["bb_upper"] = df["bb_middle"] + (rolling_std * std)
            df["bb_lower"] = df["bb_middle"] - (rolling_std * std)
        return df
        
    def get_latest(self, symbol: str) -> Optional[Dict]:
        """Get latest indicator values for a symbol."""
        if symbol not in self._cache or self._cache[symbol].empty:
            return None
            
        latest = self._cache[symbol].iloc[-1].to_dict()
        return latest
        
    def check_ema_alignment(self, symbol: str) -> bool:
        """Check if EMAs are aligned bullishly (price > EMA9 > EMA21)."""
        latest = self.get_latest(symbol)
        if not latest:
            return False
            
        price = latest.get("close", 0)
        ema9 = latest.get("ema_9", 0)
        ema21 = latest.get("ema_21", 0)
        
        return price > ema9 > ema21
