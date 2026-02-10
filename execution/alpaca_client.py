"""
Alpaca Execution Client Module
Handles order placement, management, and account operations.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional
from alpaca_trade_api.rest import REST, TimeFrame
from loguru import logger


class OrderType(Enum):
    """Order types."""
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class OrderSide(Enum):
    """Order sides."""
    BUY = "buy"
    SELL = "sell"


class TimeInForce(Enum):
    """Time in force options."""
    DAY = "day"
    GTC = "gtc"
    IOC = "ioc"
    FOK = "fok"


@dataclass
class OrderResult:
    """Result of an order submission."""
    success: bool
    order_id: Optional[str]
    symbol: str
    side: str
    quantity: int
    order_type: str
    status: str
    message: str
    filled_price: Optional[float] = None
    filled_at: Optional[datetime] = None


class AlpacaClient:
    """
    Alpaca Trading Client
    
    Handles:
    - Market/Limit/Stop orders
    - Bracket orders (entry + stop loss + take profit)
    - OCO orders
    - Position management
    - Account information
    """
    
    def __init__(self, api_key: str, secret_key: str, base_url: str, data_feed: str = "iex"):
        self.api_key = api_key
        self.secret_key = secret_key
        self.base_url = base_url
        self.data_feed = data_feed
        
        # Initialize REST client
        self.api = REST(
            key_id=api_key,
            secret_key=secret_key,
            base_url=base_url,
        )
        
        logger.info(f"Alpaca client initialized (endpoint: {base_url})")
        
    def get_account(self) -> Dict:
        """Get account information."""
        account = self.api.get_account()
        return {
            "id": account.id,
            "status": account.status,
            "currency": account.currency,
            "cash": float(account.cash),
            "buying_power": float(account.buying_power),
            "portfolio_value": float(account.portfolio_value),
            "equity": float(account.equity),
            "daytrading_buying_power": float(account.daytrading_buying_power),
            "pattern_day_trader": account.pattern_day_trader,
            "trading_blocked": account.trading_blocked,
            "account_blocked": account.account_blocked,
        }
        
    def get_position(self, symbol: str) -> Optional[Dict]:
        """Get position for a symbol."""
        try:
            position = self.api.get_position(symbol)
            return {
                "symbol": position.symbol,
                "qty": int(position.qty),
                "side": position.side,
                "avg_entry_price": float(position.avg_entry_price),
                "market_value": float(position.market_value),
                "unrealized_pl": float(position.unrealized_pl),
                "unrealized_plpc": float(position.unrealized_plpc),
                "current_price": float(position.current_price),
            }
        except Exception:
            return None
            
    def get_all_positions(self) -> List[Dict]:
        """Get all open positions."""
        positions = self.api.list_positions()
        return [
            {
                "symbol": p.symbol,
                "qty": int(p.qty),
                "side": p.side,
                "avg_entry_price": float(p.avg_entry_price),
                "market_value": float(p.market_value),
                "unrealized_pl": float(p.unrealized_pl),
            }
            for p in positions
        ]
        
    def submit_market_order(
        self,
        symbol: str,
        qty: int,
        side: OrderSide,
        time_in_force: TimeInForce = TimeInForce.DAY
    ) -> OrderResult:
        """Submit a market order."""
        try:
            order = self.api.submit_order(
                symbol=symbol,
                qty=qty,
                side=side.value,
                type="market",
                time_in_force=time_in_force.value,
            )
            
            logger.info(f"Market order submitted: {side.value} {qty} {symbol}")
            
            return OrderResult(
                success=True,
                order_id=order.id,
                symbol=symbol,
                side=side.value,
                quantity=qty,
                order_type="market",
                status=order.status,
                message="Order submitted successfully"
            )
            
        except Exception as e:
            logger.error(f"Market order failed: {e}")
            return OrderResult(
                success=False,
                order_id=None,
                symbol=symbol,
                side=side.value,
                quantity=qty,
                order_type="market",
                status="failed",
                message=str(e)
            )
            
    def submit_limit_order(
        self,
        symbol: str,
        qty: int,
        side: OrderSide,
        limit_price: float,
        time_in_force: TimeInForce = TimeInForce.DAY
    ) -> OrderResult:
        """Submit a limit order."""
        try:
            order = self.api.submit_order(
                symbol=symbol,
                qty=qty,
                side=side.value,
                type="limit",
                time_in_force=time_in_force.value,
                limit_price=limit_price,
            )
            
            logger.info(f"Limit order submitted: {side.value} {qty} {symbol} @ {limit_price}")
            
            return OrderResult(
                success=True,
                order_id=order.id,
                symbol=symbol,
                side=side.value,
                quantity=qty,
                order_type="limit",
                status=order.status,
                message="Order submitted successfully"
            )
            
        except Exception as e:
            logger.error(f"Limit order failed: {e}")
            return OrderResult(
                success=False,
                order_id=None,
                symbol=symbol,
                side=side.value,
                quantity=qty,
                order_type="limit",
                status="failed",
                message=str(e)
            )
            
    def submit_bracket_order(
        self,
        symbol: str,
        qty: int,
        side: OrderSide,
        entry_price: Optional[float],  # None for market entry
        stop_loss: float,
        take_profit: float,
        time_in_force: TimeInForce = TimeInForce.GTC,  # GTC so SL/TP don't expire overnight!
        trail_percent: Optional[float] = None  # Use trailing stop instead of fixed
    ) -> OrderResult:
        """
        Submit a bracket order (entry + stop loss + take profit).
        All legs are handled atomically by Alpaca.
        
        Using GTC (Good Till Canceled) so stop-loss and take-profit
        remain active overnight and in after-hours trading.
        """
        try:
            order_params = {
                "symbol": symbol,
                "qty": qty,
                "side": side.value,
                "time_in_force": time_in_force.value,
                "order_class": "bracket",
                "take_profit": {"limit_price": take_profit},
            }
            
            # Check if trailing stop should be used
            # Alpaca requires stop_price even with trail_percent
            if trail_percent is not None:
                order_params["stop_loss"] = {
                    "stop_price": stop_loss,
                    "trail_percent": trail_percent
                }
            else:
                order_params["stop_loss"] = {"stop_price": stop_loss}
            
            # Market or limit entry
            if entry_price is None:
                order_params["type"] = "market"
            else:
                order_params["type"] = "limit"
                order_params["limit_price"] = entry_price
                
            order = self.api.submit_order(**order_params)
            
            logger.info(
                f"Bracket order submitted: {side.value} {qty} {symbol} "
                f"(SL: {stop_loss}, TP: {take_profit})"
            )
            
            return OrderResult(
                success=True,
                order_id=order.id,
                symbol=symbol,
                side=side.value,
                quantity=qty,
                order_type="bracket",
                status=order.status,
                message=f"Bracket order submitted (SL: {stop_loss}, TP: {take_profit})"
            )
            
        except Exception as e:
            logger.error(f"Bracket order failed: {e}")
            return OrderResult(
                success=False,
                order_id=None,
                symbol=symbol,
                side=side.value,
                quantity=qty,
                order_type="bracket",
                status="failed",
                message=str(e)
            )
            
    def submit_oco_order(
        self,
        symbol: str,
        qty: int,
        side: OrderSide,
        stop_price: float,
        limit_price: float,
        time_in_force: TimeInForce = TimeInForce.DAY
    ) -> OrderResult:
        """
        Submit an OCO (One Cancels Other) order.
        Used for exit orders with both stop loss and take profit.
        """
        try:
            order = self.api.submit_order(
                symbol=symbol,
                qty=qty,
                side=side.value,
                type="limit",
                time_in_force=time_in_force.value,
                order_class="oco",
                stop_loss={"stop_price": stop_price},
                take_profit={"limit_price": limit_price},
            )
            
            logger.info(
                f"OCO order submitted: {side.value} {qty} {symbol} "
                f"(Stop: {stop_price}, Limit: {limit_price})"
            )
            
            return OrderResult(
                success=True,
                order_id=order.id,
                symbol=symbol,
                side=side.value,
                quantity=qty,
                order_type="oco",
                status=order.status,
                message="OCO order submitted"
            )
            
        except Exception as e:
            logger.error(f"OCO order failed: {e}")
            return OrderResult(
                success=False,
                order_id=None,
                symbol=symbol,
                side=side.value,
                quantity=qty,
                order_type="oco",
                status="failed",
                message=str(e)
            )
            
    def cancel_order(self, order_id: str) -> bool:
        """Cancel an open order."""
        try:
            self.api.cancel_order(order_id)
            logger.info(f"Order {order_id} cancelled")
            return True
        except Exception as e:
            logger.error(f"Cancel order failed: {e}")
            return False
            
    def cancel_all_orders(self) -> bool:
        """Cancel all open orders."""
        try:
            self.api.cancel_all_orders()
            logger.info("All orders cancelled")
            return True
        except Exception as e:
            logger.error(f"Cancel all orders failed: {e}")
            return False
            
    def close_position(self, symbol: str) -> OrderResult:
        """Close an entire position."""
        try:
            order = self.api.close_position(symbol)
            logger.info(f"Position closed: {symbol}")
            
            return OrderResult(
                success=True,
                order_id=order.id,
                symbol=symbol,
                side="sell",
                quantity=int(order.qty),
                order_type="market",
                status=order.status,
                message="Position closed"
            )
        except Exception as e:
            logger.error(f"Close position failed: {e}")
            return OrderResult(
                success=False,
                order_id=None,
                symbol=symbol,
                side="sell",
                quantity=0,
                order_type="market",
                status="failed",
                message=str(e)
            )
            
    def close_all_positions(self) -> bool:
        """Close all open positions."""
        try:
            self.api.close_all_positions()
            logger.info("All positions closed")
            return True
        except Exception as e:
            logger.error(f"Close all positions failed: {e}")
            return False
            
    def get_order(self, order_id: str) -> Optional[Dict]:
        """Get order by ID."""
        try:
            order = self.api.get_order(order_id)
            return {
                "id": order.id,
                "symbol": order.symbol,
                "side": order.side,
                "qty": order.qty,
                "filled_qty": order.filled_qty,
                "type": order.type,
                "status": order.status,
                "filled_avg_price": order.filled_avg_price,
                "created_at": order.created_at,
                "filled_at": order.filled_at,
            }
        except Exception:
            return None
            
    def get_orders(self, status: str = "open") -> List[Dict]:
        """Get orders by status."""
        orders = self.api.list_orders(status=status)
        return [
            {
                "id": o.id,
                "symbol": o.symbol,
                "side": o.side,
                "qty": o.qty,
                "type": o.type,
                "status": o.status,
            }
            for o in orders
        ]
        
    def is_market_open(self) -> bool:
        """Check if market is currently open."""
        clock = self.api.get_clock()
        return clock.is_open
        
    def get_market_hours(self) -> Dict:
        """Get today's market hours."""
        clock = self.api.get_clock()
        return {
            "is_open": clock.is_open,
            "next_open": clock.next_open,
            "next_close": clock.next_close,
        }
