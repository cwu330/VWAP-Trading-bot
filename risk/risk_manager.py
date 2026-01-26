"""
Risk Management Engine Module
Final authority on trade execution - enforces capital controls and risk limits.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from loguru import logger


@dataclass
class RiskCheck:
    """Result of a risk check."""
    passed: bool
    reason: str
    details: Dict = None


class RiskManager:
    """
    Risk Management Engine
    
    Enforces:
    - Max daily loss limits
    - Position size limits
    - Maximum open positions
    - Per-trade risk limits
    - Time-based trading rules
    - Circuit breakers
    """
    
    def __init__(self, config: dict, initial_capital: float):
        self.config = config
        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        
        # Capital controls
        capital_config = config.get("capital", {})
        self.max_portfolio_risk = capital_config.get("max_portfolio_risk", 0.02)
        self.max_daily_loss = capital_config.get("max_daily_loss", 0.05)
        self.max_position_size = capital_config.get("max_position_size", 0.10)
        
        # Position limits
        positions_config = config.get("positions", {})
        self.max_open_positions = positions_config.get("max_open_positions", 5)
        self.max_positions_per_symbol = positions_config.get("max_positions_per_symbol", 1)
        
        # Trade limits
        trade_config = config.get("trade", {})
        self.max_risk_per_trade = trade_config.get("max_risk_per_trade", 0.01)
        self.default_stop_loss_pct = trade_config.get("default_stop_loss_pct", 0.02)
        self.default_take_profit_pct = trade_config.get("default_take_profit_pct", 0.04)
        
        # Circuit breakers
        cb_config = config.get("circuit_breakers", {})
        self.max_consecutive_losses = cb_config.get("consecutive_losses", 3)
        self.pause_duration = cb_config.get("pause_duration_minutes", 30)
        self.daily_loss_halt = cb_config.get("daily_loss_halt", True)
        
        # State tracking
        self.daily_pnl = 0.0
        self.open_positions: Dict[str, Dict] = {}
        self.consecutive_losses = 0
        self.paused_until: Optional[datetime] = None
        self.trades_today: List[Dict] = []
        
    def reset_daily(self):
        """Reset daily counters (call at market open)."""
        self.daily_pnl = 0.0
        self.consecutive_losses = 0
        self.paused_until = None
        self.trades_today = []
        logger.info("Daily risk counters reset")
        
    def update_capital(self, new_capital: float):
        """Update current capital after trades."""
        self.current_capital = new_capital
        
    def record_trade_result(self, pnl: float):
        """Record a trade result for risk tracking."""
        self.daily_pnl += pnl
        
        if pnl < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0
            
        self.trades_today.append({
            "pnl": pnl,
            "timestamp": datetime.now(),
            "cumulative_daily_pnl": self.daily_pnl
        })
        
        # Check circuit breakers
        self._check_circuit_breakers()
        
    def _check_circuit_breakers(self):
        """Check and activate circuit breakers if needed."""
        # Consecutive losses breaker
        if self.consecutive_losses >= self.max_consecutive_losses:
            self.paused_until = datetime.now() + timedelta(minutes=self.pause_duration)
            logger.warning(
                f"Circuit breaker: {self.consecutive_losses} consecutive losses. "
                f"Paused until {self.paused_until}"
            )
            
        # Daily loss breaker
        daily_loss_pct = abs(self.daily_pnl) / self.initial_capital
        if self.daily_loss_halt and self.daily_pnl < 0 and daily_loss_pct >= self.max_daily_loss:
            self.paused_until = datetime.now() + timedelta(hours=24)
            logger.warning(
                f"Circuit breaker: Daily loss limit hit ({daily_loss_pct:.2%}). "
                f"Trading halted for the day."
            )
            
    def add_position(self, symbol: str, position_data: Dict):
        """Track an open position."""
        self.open_positions[symbol] = position_data
        
    def remove_position(self, symbol: str):
        """Remove a closed position."""
        if symbol in self.open_positions:
            del self.open_positions[symbol]
            
    def check_trade_allowed(self, symbol: str, entry_price: float, quantity: int) -> RiskCheck:
        """
        Comprehensive risk check before placing a trade.
        
        Args:
            symbol: Stock symbol
            entry_price: Proposed entry price
            quantity: Number of shares
            
        Returns:
            RiskCheck with passed/failed status and reason
        """
        checks = []
        
        # Check 1: Circuit breaker pause
        if self.paused_until and datetime.now() < self.paused_until:
            return RiskCheck(
                passed=False,
                reason=f"Trading paused until {self.paused_until}",
                details={"paused_until": self.paused_until}
            )
        checks.append("Circuit breaker: OK")
        
        # Check 2: Daily loss limit
        daily_loss_pct = abs(self.daily_pnl) / self.initial_capital if self.daily_pnl < 0 else 0
        if daily_loss_pct >= self.max_daily_loss:
            return RiskCheck(
                passed=False,
                reason=f"Daily loss limit reached ({daily_loss_pct:.2%})",
                details={"daily_pnl": self.daily_pnl, "limit": self.max_daily_loss}
            )
        checks.append("Daily loss limit: OK")
        
        # Check 3: Max open positions
        if len(self.open_positions) >= self.max_open_positions:
            return RiskCheck(
                passed=False,
                reason=f"Max open positions reached ({self.max_open_positions})",
                details={"open_positions": len(self.open_positions)}
            )
        checks.append("Max positions: OK")
        
        # Check 4: Existing position in symbol (prevent duplicates)
        if symbol in self.open_positions:
            return RiskCheck(
                passed=False,
                reason=f"Already have open position in {symbol}",
                details={"symbol": symbol, "existing": self.open_positions[symbol]}
            )
        checks.append("Symbol position: OK")
        
        # Check 5: Position size limit
        position_value = entry_price * quantity
        position_pct = position_value / self.current_capital
        if position_pct > self.max_position_size:
            return RiskCheck(
                passed=False,
                reason=f"Position size too large ({position_pct:.2%} > {self.max_position_size:.2%})",
                details={"position_pct": position_pct, "limit": self.max_position_size}
            )
        checks.append("Position size: OK")
        
        # All checks passed
        return RiskCheck(
            passed=True,
            reason="All risk checks passed",
            details={"checks": checks}
        )
        
    def calculate_position_size(self, entry_price: float, stop_loss: float) -> int:
        """
        Calculate position size based on risk per trade.
        
        Args:
            entry_price: Entry price
            stop_loss: Stop loss price
            
        Returns:
            Number of shares to trade
        """
        risk_amount = self.current_capital * self.max_risk_per_trade
        risk_per_share = abs(entry_price - stop_loss)
        
        if risk_per_share <= 0:
            logger.warning("Invalid stop loss, using default")
            risk_per_share = entry_price * self.default_stop_loss_pct
            
        shares = int(risk_amount / risk_per_share)
        
        # Apply position size limit
        max_shares_by_capital = int(
            (self.current_capital * self.max_position_size) / entry_price
        )
        shares = min(shares, max_shares_by_capital)
        
        return max(1, shares)  # At least 1 share
        
    def get_status(self) -> Dict:
        """Get current risk manager status."""
        return {
            "current_capital": self.current_capital,
            "daily_pnl": self.daily_pnl,
            "daily_pnl_pct": self.daily_pnl / self.initial_capital,
            "open_positions": len(self.open_positions),
            "max_open_positions": self.max_open_positions,
            "consecutive_losses": self.consecutive_losses,
            "paused": self.paused_until is not None and datetime.now() < self.paused_until,
            "paused_until": self.paused_until,
            "trades_today": len(self.trades_today),
        }
