"""
Trading Bot Main Entry Point
Orchestrates all components for live trading.
"""

import asyncio
import os
import signal
import sys
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

# EST timezone for market hours
EST = ZoneInfo("America/New_York")

import yaml
from dotenv import load_dotenv
from loguru import logger

# Local imports
from data.market_stream import MarketDataStream
from data.indicators import IndicatorEngine
from strategy.vwap_reclaim import VWAPReclaimStrategy, SignalType
from strategy.mean_reversion import MeanReversionStrategy
from risk.risk_manager import RiskManager
from execution.alpaca_client import AlpacaClient, OrderSide
from storage.trade_store import TradeStore
from utils.alerts import AlertManager
from utils.logger import setup_logger


class TradingBot:
    """
    Main Trading Bot Class
    Coordinates all components for automated trading.
    """
    
    def __init__(self, config_dir: str = "config"):
        # Load environment variables
        load_dotenv()
        
        # Setup logging
        setup_logger(log_level="INFO")
        
        # Load configurations
        self.broker_config = self._load_config(f"{config_dir}/broker.yaml")
        self.risk_config = self._load_config(f"{config_dir}/risk.yaml")
        self.strategy_config = self._load_config(f"{config_dir}/strategy.yaml")
        
        # Get API credentials
        self.api_key = os.getenv("ALPACA_API_KEY")
        self.secret_key = os.getenv("ALPACA_SECRET_KEY")
        self.base_url = os.getenv("ALPACA_BASE_URL", "https://paper-api.alpaca.markets")
        self.data_feed = os.getenv("ALPACA_DATA_FEED", "iex")
        
        if not self.api_key or not self.secret_key:
            raise ValueError("ALPACA_API_KEY and ALPACA_SECRET_KEY must be set in .env")
            
        # Initialize components
        self._init_components()
        
        # State
        self._running = False
        self._shutdown_event = asyncio.Event()
        
    def _load_config(self, path: str) -> dict:
        """Load YAML configuration file."""
        with open(path, "r") as f:
            return yaml.safe_load(f)
            
    def _init_components(self):
        """Initialize all trading components."""
        # Get watchlist from strategy config
        watchlist = self.strategy_config.get("strategy", {}).get("watchlist", ["SPY"])
        
        # Alpaca client for execution
        self.client = AlpacaClient(
            api_key=self.api_key,
            secret_key=self.secret_key,
            base_url=self.base_url,
            data_feed=self.data_feed,
        )
        
        # Get account info for risk manager
        account = self.client.get_account()
        initial_capital = account["portfolio_value"]
        
        # Market data stream
        self.data_stream = MarketDataStream(
            api_key=self.api_key,
            secret_key=self.secret_key,
            symbols=watchlist,
            data_feed=self.data_feed,
        )
        
        # Indicator engine
        self.indicators = IndicatorEngine(
            config=self.strategy_config.get("strategy", {})
        )
        
        # Strategy engines (VWAP Reclaim + Mean Reversion)
        self.vwap_strategy = VWAPReclaimStrategy(
            config=self.strategy_config.get("strategy", {})
        )
        self.mean_reversion_strategy = MeanReversionStrategy(
            config=self.strategy_config.get("strategy", {})
        )
        
        # Check if mean reversion is enabled
        mr_config = self.strategy_config.get("strategy", {}).get("mean_reversion", {})
        self.mean_reversion_enabled = mr_config.get("enabled", False)
        
        # Keep reference to primary strategy for compatibility
        self.strategy = self.vwap_strategy
        
        # Trailing stop settings
        exit_config = self.strategy_config.get("strategy", {}).get("exit", {})
        self.use_trailing_stop = exit_config.get("trailing_stop", False)
        self.trailing_stop_pct = exit_config.get("trailing_stop_pct", 0.01)  # 1% default
        
        # End-of-day auto-close time (EST)
        eod_time_str = exit_config.get("eod_exit_time", "15:45")
        self.eod_exit_time = time.fromisoformat(eod_time_str)
        self._eod_exit_done = False  # Track if we've done EOD exit today
        
        # Risk manager
        self.risk_manager = RiskManager(
            config=self.risk_config.get("risk", {}),
            initial_capital=initial_capital,
        )
        
        # Trade storage
        self.trade_store = TradeStore()
        
        # Alert manager
        self.alerts = AlertManager()
        
        logger.info(f"Trading bot initialized with capital: ${initial_capital:,.2f}")
        logger.info(f"Watchlist: {watchlist}")
        
    async def _on_bar(self, bar: dict):
        """Process incoming bar data."""
        symbol = bar["symbol"]
        
        # Check for end-of-day auto-close
        await self._check_eod_exit()
        
        # Get bars DataFrame and calculate indicators
        df = self.data_stream.get_bars_df(symbol)
        if df.empty or len(df) < 20:
            return  # Need enough data for indicators
            
        df = self.indicators.calculate_all(df, symbol)
        latest = self.indicators.get_latest(symbol)
        
        if not latest:
            return
            
        # Try VWAP Reclaim strategy first
        vwap_signal = self.vwap_strategy.generate_signal(symbol, latest)
        
        if vwap_signal.type == SignalType.LONG:
            await self._execute_long_entry(symbol, vwap_signal, latest, self.vwap_strategy)
        elif vwap_signal.type == SignalType.SHORT:
            await self._execute_short_entry(symbol, vwap_signal, latest, self.vwap_strategy)
        elif vwap_signal.type == SignalType.EXIT_LONG:
            await self._execute_exit(symbol)
        elif vwap_signal.type == SignalType.EXIT_SHORT:
            await self._execute_exit(symbol)
        elif self.mean_reversion_enabled:
            # If VWAP has no signal and mean reversion is enabled, try Mean Reversion
            mr_signal = self.mean_reversion_strategy.generate_signal(symbol, latest)
            
            if mr_signal.type == "LONG":
                await self._execute_long_entry(symbol, mr_signal, latest, self.mean_reversion_strategy)
            elif mr_signal.type == "SHORT":
                await self._execute_short_entry(symbol, mr_signal, latest, self.mean_reversion_strategy)
            elif mr_signal.type == "EXIT_LONG":
                await self._execute_exit(symbol)
            elif mr_signal.type == "EXIT_SHORT":
                await self._execute_exit(symbol)    
    async def _check_eod_exit(self):
        """Check if it's time to close all positions for end of day."""
        now = datetime.now(EST).time()
        
        # Reset flag at start of day (before 9:30 AM)
        if now < time(9, 30):
            self._eod_exit_done = False
            return
        
        # Check if we should close positions
        if now >= self.eod_exit_time and not self._eod_exit_done:
            await self._close_all_positions("End of day auto-close")
            self._eod_exit_done = True
    
    async def _close_all_positions(self, reason: str):
        """Close all open positions."""
        positions = self.client.get_all_positions()
        
        if not positions:
            logger.info(f"{reason}: No open positions to close")
            return
        
        logger.info(f"{reason}: Closing {len(positions)} position(s)")
        
        for pos in positions:
            symbol = pos["symbol"]
            try:
                result = self.client.close_position(symbol)
                if result.success:
                    self.risk_manager.remove_position(symbol)
                    logger.info(f"Closed {symbol} - {reason}")
                    self.alerts.send_trade_alert(
                        symbol=symbol,
                        side="sell (EOD)",
                        price=pos.get("current_price", 0),
                        quantity=pos["qty"],
                    )
                else:
                    logger.error(f"Failed to close {symbol}: {result.message}")
            except Exception as e:
                logger.error(f"Error closing {symbol}: {e}")            
    async def _execute_long_entry(self, symbol: str, signal, indicators: dict, strategy=None):
        """Execute a long entry with bracket order."""
        if strategy is None:
            strategy = self.strategy
            
        estimated_price = indicators.get("close", 0)
        atr = indicators.get("atr", estimated_price * 0.02)
        
        # Calculate exit levels based on estimated price
        exits = strategy.calculate_exit_levels(estimated_price, atr)
        stop_loss = exits["stop_loss"]
        take_profit = exits["take_profit"]
        
        # Calculate position size
        quantity = self.risk_manager.calculate_position_size(estimated_price, stop_loss)
        
        # Risk check
        risk_check = self.risk_manager.check_trade_allowed(symbol, estimated_price, quantity)
        
        if not risk_check.passed:
            logger.warning(f"Trade blocked: {risk_check.reason}")
            return
        
        # Determine if using trailing stop
        trail_pct = self.trailing_stop_pct if self.use_trailing_stop else None
            
        # Place bracket order
        result = self.client.submit_bracket_order(
            symbol=symbol,
            qty=quantity,
            side=OrderSide.BUY,
            entry_price=None,  # Market order
            stop_loss=stop_loss,
            take_profit=take_profit,
            trail_percent=trail_pct,
        )
        
        if result.success:
            # Use actual fill price if available, otherwise estimated
            actual_entry = result.filled_price if result.filled_price else estimated_price
            
            # Track position with actual entry price
            self.risk_manager.add_position(symbol, {
                "order_id": result.order_id,
                "entry_price": actual_entry,
                "quantity": quantity,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
            })
            
            # Store trade with actual entry price
            self.trade_store.save_trade({
                "order_id": result.order_id,
                "symbol": symbol,
                "side": "buy",
                "quantity": quantity,
                "entry_price": actual_entry,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "status": "open",
                "strategy": strategy.name,
            })
            
            # Send alert with actual entry price
            self.alerts.send_trade_alert(
                symbol=symbol,
                side="buy",
                price=actual_entry,
                quantity=quantity,
                stop_loss=stop_loss,
                take_profit=take_profit,
            )
            
            logger.info(
                f"LONG entered: {symbol} @ {actual_entry:.2f} "
                f"(SL: {stop_loss:.2f}, TP: {take_profit:.2f})"
            )
        else:
            logger.error(f"Order failed: {result.message}")
            self.alerts.send_error(f"Order failed for {symbol}: {result.message}")
    
    async def _execute_short_entry(self, symbol: str, signal, indicators: dict, strategy=None):
        """Execute a short entry with bracket order."""
        if strategy is None:
            strategy = self.strategy
            
        estimated_price = indicators.get("close", 0)
        atr = indicators.get("atr", estimated_price * 0.02)
        
        # Calculate exit levels for SHORT (inverted)
        exits = strategy.calculate_short_exit_levels(estimated_price, atr)
        stop_loss = exits["stop_loss"]      # Above entry for shorts
        take_profit = exits["take_profit"]  # Below entry for shorts
        
        # Calculate position size
        quantity = self.risk_manager.calculate_position_size(estimated_price, stop_loss)
        
        # Risk check
        risk_check = self.risk_manager.check_trade_allowed(symbol, estimated_price, quantity)
        
        if not risk_check.passed:
            logger.warning(f"Trade blocked: {risk_check.reason}")
            return
        
        # Determine if using trailing stop
        trail_pct = self.trailing_stop_pct if self.use_trailing_stop else None
            
        # Place bracket order for SHORT
        result = self.client.submit_bracket_order(
            symbol=symbol,
            qty=quantity,
            side=OrderSide.SELL,  # SELL to open short
            entry_price=None,  # Market order
            stop_loss=stop_loss,
            take_profit=take_profit,
            trail_percent=trail_pct,
        )
        
        if result.success:
            # Use actual fill price if available, otherwise estimated
            actual_entry = result.filled_price if result.filled_price else estimated_price
            
            # Track position with actual entry price
            self.risk_manager.add_position(symbol, {
                "order_id": result.order_id,
                "entry_price": actual_entry,
                "quantity": quantity,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "side": "short",
            })
            
            # Store trade with actual entry price
            self.trade_store.save_trade({
                "order_id": result.order_id,
                "symbol": symbol,
                "side": "sell",
                "quantity": quantity,
                "entry_price": actual_entry,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "status": "open",
                "strategy": strategy.name,
            })
            
            # Send alert with actual entry price
            self.alerts.send_trade_alert(
                symbol=symbol,
                side="sell",
                price=actual_entry,
                quantity=quantity,
                stop_loss=stop_loss,
                take_profit=take_profit,
            )
            
            logger.info(
                f"SHORT entered: {symbol} @ {actual_entry:.2f} "
                f"(SL: {stop_loss:.2f}, TP: {take_profit:.2f})"
            )
        else:
            logger.error(f"Order failed: {result.message}")
            self.alerts.send_error(f"Order failed for {symbol}: {result.message}")
            
    async def _execute_exit(self, symbol: str):
        """Exit an existing position."""
        result = self.client.close_position(symbol)
        
        if result.success:
            self.risk_manager.remove_position(symbol)
            logger.info(f"Position closed: {symbol}")
            
    async def _market_open_routine(self):
        """Run at market open."""
        logger.info("Market open - resetting daily counters")
        self.risk_manager.reset_daily()
        
    async def _market_close_routine(self):
        """Run at market close."""
        logger.info("Market close - generating daily summary")
        
        summary = self.trade_store.get_daily_summary()
        
        if summary["total_trades"] > 0:
            self.alerts.send_daily_summary(
                date=str(summary["date"]),
                pnl=summary["pnl"],
                total_trades=summary["total_trades"],
                winning_trades=summary["winning_trades"],
                win_rate=summary["win_rate"],
            )
            
            self.trade_store.save_daily_metrics({
                "date": summary["date"],
                "starting_capital": self.risk_manager.initial_capital,
                "ending_capital": self.risk_manager.current_capital,
                "pnl": summary["pnl"],
                "pnl_pct": summary["pnl"] / self.risk_manager.initial_capital,
                "total_trades": summary["total_trades"],
                "winning_trades": summary["winning_trades"],
                "losing_trades": summary["losing_trades"],
                "win_rate": summary["win_rate"],
                "max_drawdown": 0,  # TODO: Calculate
            })
            
    async def run(self):
        """Main run loop."""
        logger.info("Starting trading bot...")
        
        # Check market status
        if not self.client.is_market_open():
            market_hours = self.client.get_market_hours()
            logger.info(f"Market is closed. Next open: {market_hours['next_open']}")
            
        # Register bar callback
        self.data_stream.on_bar(self._on_bar)
        
        # Start streaming
        self._running = True
        
        try:
            await self.data_stream.start(
                subscribe_bars=True,
                subscribe_trades=False,
                subscribe_quotes=False,
            )
        except asyncio.CancelledError:
            logger.info("Bot shutdown requested")
        except Exception as e:
            logger.error(f"Error in main loop: {e}")
            self.alerts.send_error(str(e))
        finally:
            await self.shutdown()
            
    async def shutdown(self):
        """Graceful shutdown."""
        logger.info("Shutting down trading bot...")
        self._running = False
        
        # Stop data stream
        await self.data_stream.stop()
        
        # Run close routine
        await self._market_close_routine()
        
        logger.info("Trading bot shutdown complete")


def main():
    """Entry point."""
    bot = TradingBot()
    
    # Handle graceful shutdown
    def signal_handler(sig, frame):
        logger.info("Shutdown signal received")
        asyncio.get_event_loop().stop()
        
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Run the bot
    asyncio.run(bot.run())


if __name__ == "__main__":
    main()
