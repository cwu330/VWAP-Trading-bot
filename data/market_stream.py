"""
Market Data Stream Module
Handles WebSocket connections to Alpaca for real-time market data.
"""

import asyncio
from collections import deque
from datetime import datetime
from typing import Callable, Dict, List, Optional
import pandas as pd
from alpaca_trade_api.stream import Stream
from loguru import logger


class MarketDataStream:
    """
    Real-time market data streaming via Alpaca WebSocket.
    Buffers incoming data for indicator calculations.
    """
    
    def __init__(
        self,
        api_key: str,
        secret_key: str,
        symbols: List[str],
        data_feed: str = "iex",
        buffer_size: int = 100
    ):
        self.api_key = api_key
        self.secret_key = secret_key
        self.symbols = symbols
        self.data_feed = data_feed
        self.buffer_size = buffer_size
        
        # Data buffers (one deque per symbol)
        self.bars: Dict[str, deque] = {
            symbol: deque(maxlen=buffer_size) for symbol in symbols
        }
        self.trades: Dict[str, deque] = {
            symbol: deque(maxlen=buffer_size) for symbol in symbols
        }
        self.quotes: Dict[str, deque] = {
            symbol: deque(maxlen=buffer_size) for symbol in symbols
        }
        
        # Callbacks
        self._bar_callbacks: List[Callable] = []
        self._trade_callbacks: List[Callable] = []
        self._quote_callbacks: List[Callable] = []
        
        # Stream instance
        self._stream: Optional[Stream] = None
        self._running = False
        
    def on_bar(self, callback: Callable):
        """Register callback for bar updates."""
        self._bar_callbacks.append(callback)
        
    def on_trade(self, callback: Callable):
        """Register callback for trade updates."""
        self._trade_callbacks.append(callback)
        
    def on_quote(self, callback: Callable):
        """Register callback for quote updates."""
        self._quote_callbacks.append(callback)
        
    async def _handle_bar(self, bar):
        """Process incoming bar data."""
        symbol = bar.symbol
        bar_data = {
            "symbol": symbol,
            "timestamp": bar.timestamp,
            "open": bar.open,
            "high": bar.high,
            "low": bar.low,
            "close": bar.close,
            "volume": bar.volume,
            "vwap": bar.vwap,
        }
        
        self.bars[symbol].append(bar_data)
        logger.debug(f"Bar received: {symbol} @ {bar.close}")
        
        # Trigger callbacks
        for callback in self._bar_callbacks:
            await callback(bar_data)
            
    async def _handle_trade(self, trade):
        """Process incoming trade data."""
        symbol = trade.symbol
        trade_data = {
            "symbol": symbol,
            "timestamp": trade.timestamp,
            "price": trade.price,
            "size": trade.size,
        }
        
        self.trades[symbol].append(trade_data)
        
        for callback in self._trade_callbacks:
            await callback(trade_data)
            
    async def _handle_quote(self, quote):
        """Process incoming quote data."""
        symbol = quote.symbol
        quote_data = {
            "symbol": symbol,
            "timestamp": quote.timestamp,
            "bid": quote.bid_price,
            "bid_size": quote.bid_size,
            "ask": quote.ask_price,
            "ask_size": quote.ask_size,
        }
        
        self.quotes[symbol].append(quote_data)
        
        for callback in self._quote_callbacks:
            await callback(quote_data)
            
    def get_bars_df(self, symbol: str) -> pd.DataFrame:
        """Get buffered bars as DataFrame."""
        if symbol not in self.bars or len(self.bars[symbol]) == 0:
            return pd.DataFrame()
        return pd.DataFrame(list(self.bars[symbol]))
    
    async def start(self, subscribe_bars=True, subscribe_trades=False, subscribe_quotes=False):
        """Start the WebSocket stream."""
        logger.info(f"Starting market data stream for {self.symbols}")
        
        self._stream = Stream(
            self.api_key,
            self.secret_key,
            data_feed=self.data_feed,
        )
        
        if subscribe_bars:
            self._stream.subscribe_bars(self._handle_bar, *self.symbols)
            
        if subscribe_trades:
            self._stream.subscribe_trades(self._handle_trade, *self.symbols)
            
        if subscribe_quotes:
            self._stream.subscribe_quotes(self._handle_quote, *self.symbols)
            
        self._running = True
        await self._stream._run_forever()
        
    async def stop(self):
        """Stop the WebSocket stream."""
        logger.info("Stopping market data stream")
        self._running = False
        if self._stream:
            await self._stream.close()
