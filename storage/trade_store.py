"""
Trade Storage Module
SQLite database for storing trades, orders, and metrics.
"""

from datetime import datetime
from typing import Dict, List, Optional
from sqlalchemy import create_engine, Column, Integer, Float, String, DateTime, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from loguru import logger

Base = declarative_base()


class Trade(Base):
    """Trade record model."""
    __tablename__ = "trades"
    
    id = Column(Integer, primary_key=True)
    order_id = Column(String, unique=True)
    symbol = Column(String, index=True)
    side = Column(String)  # 'buy' or 'sell'
    quantity = Column(Integer)
    entry_price = Column(Float)
    exit_price = Column(Float, nullable=True)
    stop_loss = Column(Float)
    take_profit = Column(Float)
    status = Column(String)  # 'open', 'closed', 'cancelled'
    pnl = Column(Float, nullable=True)
    pnl_pct = Column(Float, nullable=True)
    entry_time = Column(DateTime)
    exit_time = Column(DateTime, nullable=True)
    strategy = Column(String)
    notes = Column(String, nullable=True)
    

class Order(Base):
    """Order record model."""
    __tablename__ = "orders"
    
    id = Column(Integer, primary_key=True)
    order_id = Column(String, unique=True)
    trade_id = Column(Integer, nullable=True)
    symbol = Column(String, index=True)
    side = Column(String)
    quantity = Column(Integer)
    order_type = Column(String)  # 'market', 'limit', 'stop', 'bracket'
    limit_price = Column(Float, nullable=True)
    stop_price = Column(Float, nullable=True)
    filled_price = Column(Float, nullable=True)
    status = Column(String)
    submitted_at = Column(DateTime)
    filled_at = Column(DateTime, nullable=True)
    slippage = Column(Float, nullable=True)
    

class DailyMetrics(Base):
    """Daily performance metrics model."""
    __tablename__ = "daily_metrics"
    
    id = Column(Integer, primary_key=True)
    date = Column(DateTime, unique=True)
    starting_capital = Column(Float)
    ending_capital = Column(Float)
    pnl = Column(Float)
    pnl_pct = Column(Float)
    total_trades = Column(Integer)
    winning_trades = Column(Integer)
    losing_trades = Column(Integer)
    win_rate = Column(Float)
    max_drawdown = Column(Float)
    sharpe_ratio = Column(Float, nullable=True)


class TradeStore:
    """
    SQLite storage for trades and metrics.
    """
    
    def __init__(self, db_path: str = "storage/trades.db"):
        self.db_path = db_path
        self.engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(self.engine)
        Session = sessionmaker(bind=self.engine)
        self.session = Session()
        logger.info(f"Trade store initialized: {db_path}")
        
    def save_trade(self, trade_data: Dict) -> int:
        """Save a new trade record."""
        trade = Trade(
            order_id=trade_data.get("order_id"),
            symbol=trade_data.get("symbol"),
            side=trade_data.get("side"),
            quantity=trade_data.get("quantity"),
            entry_price=trade_data.get("entry_price"),
            exit_price=trade_data.get("exit_price"),
            stop_loss=trade_data.get("stop_loss"),
            take_profit=trade_data.get("take_profit"),
            status=trade_data.get("status", "open"),
            pnl=trade_data.get("pnl"),
            pnl_pct=trade_data.get("pnl_pct"),
            entry_time=trade_data.get("entry_time", datetime.now()),
            exit_time=trade_data.get("exit_time"),
            strategy=trade_data.get("strategy"),
            notes=trade_data.get("notes"),
        )
        
        self.session.add(trade)
        self.session.commit()
        logger.debug(f"Trade saved: {trade.symbol} {trade.side}")
        return trade.id
        
    def update_trade(self, order_id: str, updates: Dict):
        """Update an existing trade."""
        trade = self.session.query(Trade).filter_by(order_id=order_id).first()
        if trade:
            for key, value in updates.items():
                if hasattr(trade, key):
                    setattr(trade, key, value)
            self.session.commit()
            logger.debug(f"Trade updated: {order_id}")
            
    def close_trade(
        self,
        order_id: str,
        exit_price: float,
        exit_time: datetime = None
    ):
        """Close a trade and calculate PnL."""
        trade = self.session.query(Trade).filter_by(order_id=order_id).first()
        if trade:
            trade.exit_price = exit_price
            trade.exit_time = exit_time or datetime.now()
            trade.status = "closed"
            
            # Calculate PnL
            if trade.side == "buy":
                trade.pnl = (exit_price - trade.entry_price) * trade.quantity
            else:
                trade.pnl = (trade.entry_price - exit_price) * trade.quantity
                
            trade.pnl_pct = trade.pnl / (trade.entry_price * trade.quantity)
            
            self.session.commit()
            logger.info(f"Trade closed: {trade.symbol} PnL: ${trade.pnl:.2f}")
            
    def save_order(self, order_data: Dict) -> int:
        """Save an order record."""
        order = Order(
            order_id=order_data.get("order_id"),
            trade_id=order_data.get("trade_id"),
            symbol=order_data.get("symbol"),
            side=order_data.get("side"),
            quantity=order_data.get("quantity"),
            order_type=order_data.get("order_type"),
            limit_price=order_data.get("limit_price"),
            stop_price=order_data.get("stop_price"),
            filled_price=order_data.get("filled_price"),
            status=order_data.get("status"),
            submitted_at=order_data.get("submitted_at", datetime.now()),
            filled_at=order_data.get("filled_at"),
            slippage=order_data.get("slippage"),
        )
        
        self.session.add(order)
        self.session.commit()
        return order.id
        
    def save_daily_metrics(self, metrics: Dict):
        """Save daily performance metrics."""
        daily = DailyMetrics(
            date=metrics.get("date", datetime.now().date()),
            starting_capital=metrics.get("starting_capital"),
            ending_capital=metrics.get("ending_capital"),
            pnl=metrics.get("pnl"),
            pnl_pct=metrics.get("pnl_pct"),
            total_trades=metrics.get("total_trades"),
            winning_trades=metrics.get("winning_trades"),
            losing_trades=metrics.get("losing_trades"),
            win_rate=metrics.get("win_rate"),
            max_drawdown=metrics.get("max_drawdown"),
            sharpe_ratio=metrics.get("sharpe_ratio"),
        )
        
        self.session.add(daily)
        self.session.commit()
        logger.info(f"Daily metrics saved for {daily.date}")
        
    def get_open_trades(self) -> List[Dict]:
        """Get all open trades."""
        trades = self.session.query(Trade).filter_by(status="open").all()
        return [self._trade_to_dict(t) for t in trades]
        
    def get_trades_by_symbol(self, symbol: str) -> List[Dict]:
        """Get all trades for a symbol."""
        trades = self.session.query(Trade).filter_by(symbol=symbol).all()
        return [self._trade_to_dict(t) for t in trades]
        
    def get_trades_by_date(self, date: datetime) -> List[Dict]:
        """Get all trades for a specific date."""
        start = datetime(date.year, date.month, date.day)
        end = datetime(date.year, date.month, date.day, 23, 59, 59)
        
        trades = self.session.query(Trade).filter(
            Trade.entry_time >= start,
            Trade.entry_time <= end
        ).all()
        
        return [self._trade_to_dict(t) for t in trades]
        
    def get_daily_summary(self, date: datetime = None) -> Dict:
        """Get daily trading summary."""
        if date is None:
            date = datetime.now()
            
        trades = self.get_trades_by_date(date)
        
        if not trades:
            return {"date": date.date(), "total_trades": 0, "pnl": 0}
            
        total_pnl = sum(t.get("pnl", 0) or 0 for t in trades)
        winning = sum(1 for t in trades if (t.get("pnl") or 0) > 0)
        losing = sum(1 for t in trades if (t.get("pnl") or 0) < 0)
        
        return {
            "date": date.date(),
            "total_trades": len(trades),
            "winning_trades": winning,
            "losing_trades": losing,
            "win_rate": winning / len(trades) if trades else 0,
            "pnl": total_pnl,
        }
        
    def _trade_to_dict(self, trade: Trade) -> Dict:
        """Convert Trade object to dictionary."""
        return {
            "id": trade.id,
            "order_id": trade.order_id,
            "symbol": trade.symbol,
            "side": trade.side,
            "quantity": trade.quantity,
            "entry_price": trade.entry_price,
            "exit_price": trade.exit_price,
            "stop_loss": trade.stop_loss,
            "take_profit": trade.take_profit,
            "status": trade.status,
            "pnl": trade.pnl,
            "pnl_pct": trade.pnl_pct,
            "entry_time": trade.entry_time,
            "exit_time": trade.exit_time,
            "strategy": trade.strategy,
        }
