"""
VWAP Reclaim Strategy Module
Generates trading signals based on price reclaiming VWAP with volume confirmation.
"""

from dataclasses import dataclass
from datetime import datetime, time
from enum import Enum
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo
import numpy as np
from loguru import logger

# Define EST timezone
EST = ZoneInfo("America/New_York")


class SignalType(Enum):
    """Trading signal types."""
    LONG = "LONG"
    SHORT = "SHORT"
    EXIT_LONG = "EXIT_LONG"
    EXIT_SHORT = "EXIT_SHORT"
    NONE = "NONE"


@dataclass
class Signal:
    """Trading signal with metadata."""
    type: SignalType
    symbol: str
    price: float
    timestamp: datetime
    reason: str
    strength: float = 1.0  # Signal strength 0-1
    indicators: Dict = None


class VWAPReclaimStrategy:
    """
    VWAP Reclaim Strategy
    
    Entry Logic:
    - Price crosses above VWAP
    - Volume > 1.5x average
    - RSI between 30-70 (not overbought/oversold)
    - EMA alignment (bullish)
    - Within trading time window
    
    Exit Logic:
    - Take profit at 2x ATR
    - Stop loss at 1x ATR
    - Time-based exit near close
    """
    
    def __init__(self, config: dict):
        self.config = config
        self.name = config.get("name", "vwap_reclaim")
        self.enabled = config.get("enabled", True)
        
        # Entry conditions
        self.entry_config = config.get("entry", {})
        self.long_config = self.entry_config.get("long", {})
        self.short_config = self.entry_config.get("short", {})
        self.short_enabled = self.short_config.get("enabled", False)
        
        # Exit conditions
        self.exit_config = config.get("exit", {})
        
        # Time filters
        self.time_filters = config.get("time_filters", {})
        
        # Track previous values for crossover detection
        self._prev_values: Dict[str, Dict] = {}
        
    def _is_trading_time(self) -> bool:
        """Check if current time is within trading window (EST)."""
        now = datetime.now(EST).time()
        
        # Parse time strings
        morning_start = time.fromisoformat(
            self.time_filters.get("active_start", "09:45")
        )
        morning_end = time.fromisoformat(
            self.time_filters.get("active_end", "11:30")
        )
        afternoon_start = time.fromisoformat(
            self.time_filters.get("afternoon_start", "14:00")
        )
        afternoon_end = time.fromisoformat(
            self.time_filters.get("afternoon_end", "15:30")
        )
        
        # Check morning session
        if morning_start <= now <= morning_end:
            return True
            
        # Check afternoon session
        if afternoon_start <= now <= afternoon_end:
            return True
            
        return False
        
    def _check_vwap_crossover(self, symbol: str, current: Dict) -> bool:
        """Check if price crossed above VWAP."""
        if symbol not in self._prev_values:
            self._prev_values[symbol] = current
            return False
            
        prev = self._prev_values[symbol]
        
        prev_price = prev.get("close", 0)
        prev_vwap = prev.get("vwap", 0)
        curr_price = current.get("close", 0)
        curr_vwap = current.get("vwap", 0)
        
        # Update previous values
        self._prev_values[symbol] = current
        
        # Check for bullish crossover
        if prev_price <= prev_vwap and curr_price > curr_vwap:
            return True
            
        return False
    
    def _check_vwap_breakdown(self, symbol: str, current: Dict) -> bool:
        """Check if price crossed below VWAP (bearish)."""
        if symbol not in self._prev_values:
            return False
            
        prev = self._prev_values[symbol]
        
        prev_price = prev.get("close", 0)
        prev_vwap = prev.get("vwap", 0)
        curr_price = current.get("close", 0)
        curr_vwap = current.get("vwap", 0)
        
        # Check for bearish crossover (price drops below VWAP)
        if prev_price >= prev_vwap and curr_price < curr_vwap:
            return True
            
        return False
    
    def _check_short_volume_condition(self, current: Dict) -> bool:
        """Check volume for short entry."""
        min_ratio = self.short_config.get("volume_ratio_min", 1.5)
        volume_ratio = current.get("volume_ratio", 0)
        return volume_ratio >= min_ratio
    
    def _check_short_rsi_condition(self, current: Dict) -> bool:
        """Check if RSI is in valid range for shorts."""
        rsi_range = self.short_config.get("rsi_range", [30, 70])
        rsi = current.get("rsi", 50)
        
        if rsi is None or np.isnan(rsi):
            return True
            
        return rsi_range[0] <= rsi <= rsi_range[1]
    
    def _check_ema_alignment_bearish(self, current: Dict) -> bool:
        """Check if EMAs are aligned bearishly (price < EMA9 < EMA21)."""
        if not self.short_config.get("ema_alignment", True):
            return True
            
        price = current.get("close", 0)
        ema9 = current.get("ema_9", 0)
        ema21 = current.get("ema_21", 0)
        
        if ema9 == 0 or ema21 == 0:
            return True
            
        return price < ema9 < ema21
        
    def _check_volume_condition(self, current: Dict) -> bool:
        """Check if volume is above threshold."""
        min_ratio = self.long_config.get("volume_ratio_min", 1.5)
        volume_ratio = current.get("volume_ratio", 0)
        return volume_ratio >= min_ratio
        
    def _check_rsi_condition(self, current: Dict) -> bool:
        """Check if RSI is in valid range."""
        rsi_range = self.long_config.get("rsi_range", [30, 70])
        rsi = current.get("rsi", 50)
        
        if rsi is None or np.isnan(rsi):
            return True  # Skip check if RSI not calculated yet
            
        return rsi_range[0] <= rsi <= rsi_range[1]
        
    def _check_ema_alignment(self, current: Dict) -> bool:
        """Check if EMAs are aligned bullishly."""
        if not self.long_config.get("ema_alignment", True):
            return True
            
        price = current.get("close", 0)
        ema9 = current.get("ema_9", 0)
        ema21 = current.get("ema_21", 0)
        
        if ema9 == 0 or ema21 == 0:
            return True  # Skip check if EMAs not calculated yet
            
        return price > ema9 > ema21
        
    def generate_signal(self, symbol: str, indicators: Dict) -> Signal:
        """
        Generate trading signal based on current indicators.
        
        Args:
            symbol: Stock symbol
            indicators: Dict of current indicator values
            
        Returns:
            Signal object with type and metadata
        """
        if not self.enabled:
            return Signal(
                type=SignalType.NONE,
                symbol=symbol,
                price=indicators.get("close", 0),
                timestamp=datetime.now(),
                reason="Strategy disabled"
            )
            
        # Check trading time
        if not self._is_trading_time():
            return Signal(
                type=SignalType.NONE,
                symbol=symbol,
                price=indicators.get("close", 0),
                timestamp=datetime.now(),
                reason="Outside trading hours"
            )
            
        # Check all entry conditions
        vwap_cross = self._check_vwap_crossover(symbol, indicators)
        volume_ok = self._check_volume_condition(indicators)
        rsi_ok = self._check_rsi_condition(indicators)
        ema_ok = self._check_ema_alignment(indicators)
        
        # All conditions must be met for LONG signal
        if vwap_cross and volume_ok and rsi_ok and ema_ok:
            logger.info(f"LONG signal generated for {symbol}")
            return Signal(
                type=SignalType.LONG,
                symbol=symbol,
                price=indicators.get("close", 0),
                timestamp=datetime.now(),
                reason="VWAP reclaim with volume confirmation",
                strength=1.0,
                indicators=indicators
            )
        
        # Check SHORT conditions if enabled
        if self.short_enabled:
            vwap_breakdown = self._check_vwap_breakdown(symbol, indicators)
            short_volume_ok = self._check_short_volume_condition(indicators)
            short_rsi_ok = self._check_short_rsi_condition(indicators)
            short_ema_ok = self._check_ema_alignment_bearish(indicators)
            
            if vwap_breakdown and short_volume_ok and short_rsi_ok and short_ema_ok:
                logger.info(f"SHORT signal generated for {symbol}")
                return Signal(
                    type=SignalType.SHORT,
                    symbol=symbol,
                    price=indicators.get("close", 0),
                    timestamp=datetime.now(),
                    reason="VWAP breakdown with volume confirmation",
                    strength=1.0,
                    indicators=indicators
                )
            
        # Build reason for no signal
        reasons = []
        if not vwap_cross:
            reasons.append("No VWAP crossover")
        if not volume_ok:
            reasons.append("Volume too low")
        if not rsi_ok:
            reasons.append("RSI out of range")
        if not ema_ok:
            reasons.append("EMA not aligned")
            
        return Signal(
            type=SignalType.NONE,
            symbol=symbol,
            price=indicators.get("close", 0),
            timestamp=datetime.now(),
            reason=", ".join(reasons) if reasons else "No signal"
        )
        
    def calculate_exit_levels(self, entry_price: float, atr: float) -> Dict:
        """
        Calculate stop loss and take profit levels.
        
        Args:
            entry_price: Entry price
            atr: Current ATR value
            
        Returns:
            Dict with stop_loss and take_profit prices
        """
        sl_multiplier = self.exit_config.get("stop_loss_atr_multiplier", 1.0)
        tp_multiplier = self.exit_config.get("take_profit_atr_multiplier", 2.0)
        
        # Calculate ATR-based stops
        atr_stop_distance = atr * sl_multiplier
        atr_profit_distance = atr * tp_multiplier
        
        # Minimum stop distance of 1.5% to avoid instant stop-outs on 1-min ATR
        min_stop_pct = 0.015  # 1.5% minimum
        min_stop_distance = entry_price * min_stop_pct
        
        # Use the LARGER of ATR-based or minimum percentage
        stop_distance = max(atr_stop_distance, min_stop_distance)
        profit_distance = max(atr_profit_distance, min_stop_distance * 2)  # 2:1 minimum R/R
        
        stop_loss = entry_price - stop_distance
        take_profit = entry_price + profit_distance
        
        return {
            "stop_loss": round(stop_loss, 2),
            "take_profit": round(take_profit, 2),
            "risk": round(stop_distance, 2),
            "reward": round(profit_distance, 2),
        }
    
    def calculate_short_exit_levels(self, entry_price: float, atr: float) -> Dict:
        """
        Calculate stop loss and take profit levels for SHORT positions.
        
        Args:
            entry_price: Entry price
            atr: Current ATR value
            
        Returns:
            Dict with stop_loss and take_profit prices (inverted for shorts)
        """
        sl_multiplier = self.exit_config.get("stop_loss_atr_multiplier", 1.0)
        tp_multiplier = self.exit_config.get("take_profit_atr_multiplier", 2.0)
        
        # Calculate ATR-based stops
        atr_stop_distance = atr * sl_multiplier
        atr_profit_distance = atr * tp_multiplier
        
        # Minimum stop distance of 1.5% to avoid instant stop-outs on 1-min ATR
        min_stop_pct = 0.015  # 1.5% minimum
        min_stop_distance = entry_price * min_stop_pct
        
        # Use the LARGER of ATR-based or minimum percentage
        stop_distance = max(atr_stop_distance, min_stop_distance)
        profit_distance = max(atr_profit_distance, min_stop_distance * 2)  # 2:1 minimum R/R
        
        # For shorts: stop is ABOVE entry, take profit is BELOW
        stop_loss = entry_price + stop_distance
        take_profit = entry_price - profit_distance
        
        return {
            "stop_loss": round(stop_loss, 2),
            "take_profit": round(take_profit, 2),
            "risk": round(stop_distance, 2),
            "reward": round(profit_distance, 2),
        }
