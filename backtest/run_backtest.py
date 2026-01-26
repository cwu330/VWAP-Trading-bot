"""
Backtesting Module
Run historical backtests using Backtrader.
"""

from datetime import datetime
from typing import Dict, List, Optional
import backtrader as bt
from loguru import logger


class VWAPReclaimBacktest(bt.Strategy):
    """
    Backtrader strategy for VWAP Reclaim.
    Mirrors the live strategy logic for historical testing.
    """
    
    params = (
        ("ema_fast", 9),
        ("ema_slow", 21),
        ("rsi_period", 14),
        ("atr_period", 14),
        ("volume_period", 20),
        ("volume_threshold", 1.5),
        ("stop_loss_atr", 1.0),
        ("take_profit_atr", 2.0),
        ("rsi_low", 30),
        ("rsi_high", 70),
    )
    
    def __init__(self):
        # Indicators
        self.ema_fast = bt.indicators.EMA(self.data.close, period=self.params.ema_fast)
        self.ema_slow = bt.indicators.EMA(self.data.close, period=self.params.ema_slow)
        self.rsi = bt.indicators.RSI(self.data.close, period=self.params.rsi_period)
        self.atr = bt.indicators.ATR(self.data, period=self.params.atr_period)
        self.volume_avg = bt.indicators.SMA(self.data.volume, period=self.params.volume_period)
        
        # VWAP approximation (typical price * volume cumsum / volume cumsum)
        self.typical_price = (self.data.high + self.data.low + self.data.close) / 3
        
        # Track previous values for crossover
        self.prev_close = None
        self.prev_vwap = None
        
        # Order tracking
        self.order = None
        self.entry_price = None
        self.stop_loss = None
        self.take_profit = None
        
    def log(self, txt, dt=None):
        """Logging function."""
        dt = dt or self.datas[0].datetime.date(0)
        logger.debug(f"{dt.isoformat()} {txt}")
        
    def notify_order(self, order):
        """Handle order notifications."""
        if order.status in [order.Submitted, order.Accepted]:
            return
            
        if order.status in [order.Completed]:
            if order.isbuy():
                self.log(f"BUY EXECUTED @ {order.executed.price:.2f}")
                self.entry_price = order.executed.price
                self.stop_loss = self.entry_price - (self.atr[0] * self.params.stop_loss_atr)
                self.take_profit = self.entry_price + (self.atr[0] * self.params.take_profit_atr)
            else:
                self.log(f"SELL EXECUTED @ {order.executed.price:.2f}")
                
        elif order.status in [order.Canceled, order.Margin, order.Rejected]:
            self.log("Order Canceled/Margin/Rejected")
            
        self.order = None
        
    def next(self):
        """Main strategy logic - called on each bar."""
        # Skip if order pending
        if self.order:
            return
            
        # Calculate VWAP approximation for the day
        vwap = self.typical_price[0]  # Simplified - use actual VWAP in live
        
        # Get current values
        close = self.data.close[0]
        volume = self.data.volume[0]
        volume_ratio = volume / self.volume_avg[0] if self.volume_avg[0] > 0 else 0
        
        # Check if we have a position
        if not self.position:
            # Entry logic
            vwap_cross = (
                self.prev_close is not None and
                self.prev_close <= self.prev_vwap and
                close > vwap
            )
            
            volume_ok = volume_ratio >= self.params.volume_threshold
            rsi_ok = self.params.rsi_low <= self.rsi[0] <= self.params.rsi_high
            ema_ok = close > self.ema_fast[0] > self.ema_slow[0]
            
            if vwap_cross and volume_ok and rsi_ok and ema_ok:
                self.log(f"BUY SIGNAL @ {close:.2f}")
                self.order = self.buy()
                
        else:
            # Exit logic
            if close <= self.stop_loss:
                self.log(f"STOP LOSS HIT @ {close:.2f}")
                self.order = self.sell()
            elif close >= self.take_profit:
                self.log(f"TAKE PROFIT HIT @ {close:.2f}")
                self.order = self.sell()
                
        # Update previous values
        self.prev_close = close
        self.prev_vwap = vwap


class Backtester:
    """
    Backtesting engine using Backtrader.
    """
    
    def __init__(self, initial_cash: float = 100000):
        self.initial_cash = initial_cash
        self.cerebro = None
        self.results = None
        
    def setup(
        self,
        strategy_class: bt.Strategy = VWAPReclaimBacktest,
        strategy_params: Dict = None
    ):
        """Set up the backtesting engine."""
        self.cerebro = bt.Cerebro()
        
        # Add strategy
        if strategy_params:
            self.cerebro.addstrategy(strategy_class, **strategy_params)
        else:
            self.cerebro.addstrategy(strategy_class)
            
        # Set initial cash
        self.cerebro.broker.setcash(self.initial_cash)
        
        # Set commission
        self.cerebro.broker.setcommission(commission=0.001)  # 0.1%
        
        # Add analyzers
        self.cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name="sharpe")
        self.cerebro.addanalyzer(bt.analyzers.DrawDown, _name="drawdown")
        self.cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name="trades")
        self.cerebro.addanalyzer(bt.analyzers.Returns, _name="returns")
        
        logger.info("Backtester setup complete")
        
    def add_data_feed(
        self,
        datapath: str,
        fromdate: datetime = None,
        todate: datetime = None
    ):
        """Add historical data feed from CSV."""
        data = bt.feeds.GenericCSVData(
            dataname=datapath,
            fromdate=fromdate,
            todate=todate,
            dtformat="%Y-%m-%d",
            datetime=0,
            open=1,
            high=2,
            low=3,
            close=4,
            volume=5,
            openinterest=-1,
        )
        self.cerebro.adddata(data)
        logger.info(f"Data feed added: {datapath}")
        
    def add_alpaca_data(
        self,
        api_key: str,
        secret_key: str,
        symbol: str,
        fromdate: datetime,
        todate: datetime,
        timeframe: str = "1D"
    ):
        """Add historical data from Alpaca API."""
        from alpaca_trade_api.rest import REST, TimeFrame
        
        api = REST(key_id=api_key, secret_key=secret_key)
        
        # Map timeframe string to TimeFrame enum
        tf_map = {
            "1Min": TimeFrame.Minute,
            "5Min": TimeFrame(5, "Min"),
            "15Min": TimeFrame(15, "Min"),
            "1H": TimeFrame.Hour,
            "1D": TimeFrame.Day,
        }
        
        tf = tf_map.get(timeframe, TimeFrame.Day)
        
        # Fetch historical bars
        bars = api.get_bars(
            symbol,
            tf,
            start=fromdate.isoformat(),
            end=todate.isoformat(),
        ).df
        
        # Convert to Backtrader format
        data = bt.feeds.PandasData(
            dataname=bars,
            datetime=None,  # Use index
            open="open",
            high="high",
            low="low",
            close="close",
            volume="volume",
        )
        
        self.cerebro.adddata(data)
        logger.info(f"Alpaca data added: {symbol} ({fromdate} to {todate})")
        
    def run(self) -> Dict:
        """Run the backtest and return results."""
        logger.info("Starting backtest...")
        
        starting_value = self.cerebro.broker.getvalue()
        self.results = self.cerebro.run()
        ending_value = self.cerebro.broker.getvalue()
        
        # Extract analytics
        strat = self.results[0]
        
        sharpe = strat.analyzers.sharpe.get_analysis()
        drawdown = strat.analyzers.drawdown.get_analysis()
        trades = strat.analyzers.trades.get_analysis()
        returns = strat.analyzers.returns.get_analysis()
        
        results = {
            "starting_value": starting_value,
            "ending_value": ending_value,
            "total_return": (ending_value - starting_value) / starting_value,
            "sharpe_ratio": sharpe.get("sharperatio"),
            "max_drawdown": drawdown.get("max", {}).get("drawdown", 0),
            "total_trades": trades.get("total", {}).get("total", 0),
            "won_trades": trades.get("won", {}).get("total", 0),
            "lost_trades": trades.get("lost", {}).get("total", 0),
            "win_rate": (
                trades.get("won", {}).get("total", 0) /
                trades.get("total", {}).get("total", 1)
            ),
        }
        
        logger.info(f"Backtest complete. Return: {results['total_return']:.2%}")
        return results
        
    def plot(self, filename: str = None):
        """Plot backtest results."""
        if self.cerebro:
            self.cerebro.plot(style="candlestick")


if __name__ == "__main__":
    # Example usage
    backtester = Backtester(initial_cash=100000)
    backtester.setup()
    
    # Add your data and run
    # backtester.add_data_feed("path/to/data.csv")
    # results = backtester.run()
    # backtester.plot()
