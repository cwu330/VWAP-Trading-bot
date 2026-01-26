"""
Backtest Runner - Test the VWAP strategy on historical data
Run: python run_test_backtest.py
"""

import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
from alpaca_trade_api.rest import REST, TimeFrame
import pandas as pd
import numpy as np

# Load environment
load_dotenv()


def get_historical_data(symbol: str, days: int = 30):
    """Fetch historical data from Alpaca."""
    api = REST(
        key_id=os.getenv("ALPACA_API_KEY"),
        secret_key=os.getenv("ALPACA_SECRET_KEY"),
        base_url=os.getenv("ALPACA_BASE_URL"),
    )
    
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    print(f"📥 Fetching {days} days of data for {symbol}...")
    
    bars = api.get_bars(
        symbol,
        TimeFrame.Minute,
        start=start_date.strftime("%Y-%m-%d"),
        end=end_date.strftime("%Y-%m-%d"),
        feed='iex'  # Use free IEX feed
    ).df
    
    if bars.empty:
        print(f"❌ No data found for {symbol}")
        return None
        
    print(f"✅ Got {len(bars)} bars")
    return bars


def calculate_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate all indicators."""
    df = df.copy()
    
    # Add date column for daily VWAP reset
    df['date'] = df.index.date
    
    # VWAP (resets daily)
    typical_price = (df['high'] + df['low'] + df['close']) / 3
    df['tp_vol'] = typical_price * df['volume']
    df['cum_tp_vol'] = df.groupby('date')['tp_vol'].cumsum()
    df['cum_vol'] = df.groupby('date')['volume'].cumsum()
    df['vwap'] = df['cum_tp_vol'] / df['cum_vol']
    
    # EMAs
    df['ema_9'] = df['close'].ewm(span=9, adjust=False).mean()
    df['ema_21'] = df['close'].ewm(span=21, adjust=False).mean()
    
    # RSI
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    df['rsi'] = 100 - (100 / (1 + rs))
    
    # ATR
    high_low = df['high'] - df['low']
    high_close = np.abs(df['high'] - df['close'].shift())
    low_close = np.abs(df['low'] - df['close'].shift())
    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    df['atr'] = true_range.rolling(window=14).mean()
    
    # Volume average
    df['volume_avg'] = df['volume'].rolling(window=20).mean()
    df['volume_ratio'] = df['volume'] / df['volume_avg']
    
    # Bollinger Bands (for mean reversion)
    bb_period = 20
    bb_std = 2.0
    df['bb_middle'] = df['close'].rolling(window=bb_period).mean()
    rolling_std = df['close'].rolling(window=bb_period).std()
    df['bb_upper'] = df['bb_middle'] + (rolling_std * bb_std)
    df['bb_lower'] = df['bb_middle'] - (rolling_std * bb_std)
    
    return df


def run_backtest(symbol: str, initial_capital: float = 100000, days: int = 30, strategy: str = 'both'):
    """Run backtest on historical data.
    
    Args:
        strategy: 'vwap', 'mean_reversion', or 'both'
    """
    
    print("=" * 60)
    print(f"📊 BACKTEST: {symbol}")
    print(f"💰 Starting Capital: ${initial_capital:,.2f}")
    print(f"📅 Period: Last {days} days")
    print(f"📈 Strategy: {strategy.upper()}")
    print("=" * 60)
    
    # Get data
    df = get_historical_data(symbol, days)
    if df is None:
        return
    
    # Calculate indicators
    df = calculate_indicators(df)
    df = df.dropna()
    
    # Backtest state
    capital = initial_capital
    position = None
    trades = []
    
    # Risk settings (matching current config - updated)
    risk_per_trade = 0.01  # 1%
    stop_loss_atr = 1.5    # 1.5x ATR stop
    take_profit_atr = 2.0  # 2x ATR target (tighter for day trading)
    trailing_stop_pct = 0.01  # 1% trailing stop - locks in profits faster
    use_trailing_stop = True
    eod_exit_hour = 15     # 3:45 PM EOD exit
    eod_exit_minute = 45
    
    # Mean reversion settings
    mr_rsi_oversold = 25
    mr_rsi_overbought = 75
    
    print("\n🔄 Running simulation...")
    print(f"   Stop Loss: {stop_loss_atr}x ATR | Take Profit: {take_profit_atr}x ATR")
    print(f"   Trailing Stop: {trailing_stop_pct*100}% | EOD Exit: {eod_exit_hour}:{eod_exit_minute:02d}")
    if strategy in ['mean_reversion', 'both']:
        print(f"   Mean Reversion: RSI < {mr_rsi_oversold} (oversold) | RSI > {mr_rsi_overbought} (overbought)")
    
    prev_close = None
    prev_vwap = None
    
    for i, (timestamp, row) in enumerate(df.iterrows()):
        close = row['close']
        vwap = row['vwap']
        volume_ratio = row['volume_ratio']
        rsi = row['rsi']
        ema_9 = row['ema_9']
        ema_21 = row['ema_21']
        atr = row['atr']
        bb_upper = row['bb_upper']
        bb_lower = row['bb_lower']
        bb_middle = row['bb_middle']
        
        # Check time (only trade 9:45-11:30 and 14:00-15:30)
        hour = timestamp.hour
        minute = timestamp.minute
        time_ok = (9 <= hour <= 11) or (14 <= hour <= 15)
        
        if position is None:
            # === VWAP RECLAIM SIGNALS ===
            vwap_long_signal = False
            vwap_short_signal = False
            
            if strategy in ['vwap', 'both']:
                # VWAP LONG Entry conditions
                vwap_cross_up = (prev_close is not None and 
                             prev_close <= prev_vwap and 
                             close > vwap)
                volume_ok = volume_ratio >= 1.5
                rsi_ok = 30 <= rsi <= 70
                ema_ok_long = close > ema_9 > ema_21
                
                # VWAP SHORT Entry conditions
                vwap_cross_down = (prev_close is not None and
                                  prev_close >= prev_vwap and
                                  close < vwap)
                ema_ok_short = close < ema_9 < ema_21
                
                vwap_long_signal = vwap_cross_up and volume_ok and rsi_ok and ema_ok_long and time_ok
                vwap_short_signal = vwap_cross_down and volume_ok and rsi_ok and ema_ok_short and time_ok
            
            # === MEAN REVERSION SIGNALS ===
            mr_long_signal = False
            mr_short_signal = False
            
            if strategy in ['mean_reversion', 'both']:
                # Mean Reversion LONG: RSI oversold + price below lower BB
                mr_long_signal = rsi < mr_rsi_oversold and close < bb_lower and time_ok
                
                # Mean Reversion SHORT: RSI overbought + price above upper BB
                mr_short_signal = rsi > mr_rsi_overbought and close > bb_upper and time_ok
            
            # === EXECUTE ENTRY ===
            signal_type = None
            if vwap_long_signal:
                signal_type = 'VWAP_LONG'
            elif vwap_short_signal:
                signal_type = 'VWAP_SHORT'
            elif mr_long_signal:
                signal_type = 'MR_LONG'
            elif mr_short_signal:
                signal_type = 'MR_SHORT'
                
            if signal_type in ['VWAP_LONG', 'MR_LONG']:
                # LONG entry
                atr_stop_distance = atr * stop_loss_atr
                min_stop_distance = close * 0.015  # 1.5% minimum (matches live bot)
                stop_distance = max(atr_stop_distance, min_stop_distance)
                
                stop_loss = close - stop_distance
                risk_amount = capital * risk_per_trade
                shares = int(risk_amount / stop_distance)
                shares = max(1, min(shares, int(capital * 0.1 / close)))
                
                # For mean reversion, target is middle band, for VWAP use ATR
                if signal_type == 'MR_LONG':
                    take_profit = bb_middle  # Target middle band
                else:
                    atr_profit_distance = take_profit_atr * atr
                    profit_distance = max(atr_profit_distance, min_stop_distance * 2)
                    take_profit = close + profit_distance
                
                position = {
                    'entry_price': close,
                    'shares': shares,
                    'stop_loss': stop_loss,
                    'take_profit': take_profit,
                    'entry_time': timestamp,
                    'side': 'LONG',
                    'highest_price': close,
                    'strategy': signal_type,
                }
                
            elif signal_type in ['VWAP_SHORT', 'MR_SHORT']:
                # SHORT entry
                atr_stop_distance = atr * stop_loss_atr
                min_stop_distance = close * 0.015  # 1.5% minimum (matches live bot)
                stop_distance = max(atr_stop_distance, min_stop_distance)
                
                stop_loss = close + stop_distance
                risk_amount = capital * risk_per_trade
                shares = int(risk_amount / stop_distance)
                shares = max(1, min(shares, int(capital * 0.1 / close)))
                
                # For mean reversion, target is middle band, for VWAP use ATR
                if signal_type == 'MR_SHORT':
                    take_profit = bb_middle  # Target middle band
                else:
                    atr_profit_distance = take_profit_atr * atr
                    profit_distance = max(atr_profit_distance, min_stop_distance * 2)
                    take_profit = close - profit_distance
                
                position = {
                    'entry_price': close,
                    'shares': shares,
                    'stop_loss': stop_loss,
                    'take_profit': take_profit,
                    'entry_time': timestamp,
                    'side': 'SHORT',
                    'lowest_price': close,
                    'strategy': signal_type,
                }
                
        elif position is not None:
            # Update trailing stop
            if use_trailing_stop:
                if position.get('side') == 'LONG':
                    # Track highest price for long
                    if close > position.get('highest_price', close):
                        position['highest_price'] = close
                        # Update stop to trail below highest
                        new_stop = position['highest_price'] * (1 - trailing_stop_pct)
                        if new_stop > position['stop_loss']:
                            position['stop_loss'] = new_stop
                            
                elif position.get('side') == 'SHORT':
                    # Track lowest price for short
                    if close < position.get('lowest_price', close):
                        position['lowest_price'] = close
                        # Update stop to trail above lowest
                        new_stop = position['lowest_price'] * (1 + trailing_stop_pct)
                        if new_stop < position['stop_loss']:
                            position['stop_loss'] = new_stop
            
            # Check exit conditions based on position side
            if position.get('side') == 'LONG':
                if close <= position['stop_loss']:
                    # Stop loss hit
                    pnl = (close - position['entry_price']) * position['shares']
                    capital += pnl
                    trades.append({
                        'entry_time': position['entry_time'],
                        'exit_time': timestamp,
                        'entry_price': position['entry_price'],
                        'exit_price': close,
                        'shares': position['shares'],
                        'pnl': pnl,
                        'side': 'LONG',
                        'exit_reason': 'STOP LOSS' if not use_trailing_stop else 'TRAILING STOP',
                        'strategy': position.get('strategy', 'VWAP'),
                    })
                    position = None
                    
                elif close >= position['take_profit']:
                    # Take profit hit
                    pnl = (close - position['entry_price']) * position['shares']
                    capital += pnl
                    trades.append({
                        'entry_time': position['entry_time'],
                        'exit_time': timestamp,
                        'entry_price': position['entry_price'],
                        'exit_price': close,
                        'shares': position['shares'],
                        'pnl': pnl,
                        'side': 'LONG',
                        'exit_reason': 'TAKE PROFIT',
                        'strategy': position.get('strategy', 'VWAP'),
                    })
                    position = None
                    
            elif position.get('side') == 'SHORT':
                if close >= position['stop_loss']:
                    # Stop loss hit (price went up)
                    pnl = (position['entry_price'] - close) * position['shares']
                    capital += pnl
                    trades.append({
                        'entry_time': position['entry_time'],
                        'exit_time': timestamp,
                        'entry_price': position['entry_price'],
                        'exit_price': close,
                        'shares': position['shares'],
                        'pnl': pnl,
                        'side': 'SHORT',
                        'exit_reason': 'STOP LOSS' if not use_trailing_stop else 'TRAILING STOP',
                        'strategy': position.get('strategy', 'VWAP'),
                    })
                    position = None
                    
                elif close <= position['take_profit']:
                    # Take profit hit (price went down)
                    pnl = (position['entry_price'] - close) * position['shares']
                    capital += pnl
                    trades.append({
                        'entry_time': position['entry_time'],
                        'exit_time': timestamp,
                        'entry_price': position['entry_price'],
                        'exit_price': close,
                        'shares': position['shares'],
                        'pnl': pnl,
                        'side': 'SHORT',
                        'exit_reason': 'TAKE PROFIT',
                        'strategy': position.get('strategy', 'VWAP'),
                    })
                    position = None
            
            # EOD Exit - close any position at 3:45 PM
            if position is not None and hour == eod_exit_hour and minute >= eod_exit_minute:
                if position.get('side') == 'LONG':
                    pnl = (close - position['entry_price']) * position['shares']
                else:
                    pnl = (position['entry_price'] - close) * position['shares']
                capital += pnl
                trades.append({
                    'entry_time': position['entry_time'],
                    'exit_time': timestamp,
                    'entry_price': position['entry_price'],
                    'exit_price': close,
                    'shares': position['shares'],
                    'pnl': pnl,
                    'side': position.get('side', 'LONG'),
                    'exit_reason': 'EOD EXIT',
                    'strategy': position.get('strategy', 'VWAP'),
                })
                position = None
        
        prev_close = close
        prev_vwap = vwap
    
    # Close any remaining position at last price
    if position is not None:
        close = df.iloc[-1]['close']
        if position.get('side') == 'LONG':
            pnl = (close - position['entry_price']) * position['shares']
        else:
            pnl = (position['entry_price'] - close) * position['shares']
        capital += pnl
        trades.append({
            'entry_time': position['entry_time'],
            'exit_time': df.index[-1],
            'entry_price': position['entry_price'],
            'exit_price': close,
            'shares': position['shares'],
            'pnl': pnl,
            'side': position.get('side', 'LONG'),
            'exit_reason': 'END OF TEST',
            'strategy': position.get('strategy', 'VWAP'),
        })
    
    # Results
    print("\n" + "=" * 60)
    print("📈 BACKTEST RESULTS")
    print("=" * 60)
    
    if not trades:
        print("❌ No trades were made during this period.")
        print("   This could mean:")
        print("   - Entry conditions weren't met")
        print("   - Not enough volatility")
        print("   - Try a different symbol or longer period")
        return
    
    total_pnl = sum(t['pnl'] for t in trades)
    winners = [t for t in trades if t['pnl'] > 0]
    losers = [t for t in trades if t['pnl'] < 0]
    win_rate = len(winners) / len(trades) * 100 if trades else 0
    
    # Count longs vs shorts
    long_trades = [t for t in trades if t.get('side') == 'LONG']
    short_trades = [t for t in trades if t.get('side') == 'SHORT']
    
    # Count by strategy
    vwap_trades = [t for t in trades if 'VWAP' in t.get('strategy', '')]
    mr_trades = [t for t in trades if 'MR' in t.get('strategy', '')]
    
    print(f"\n💰 Final Capital:    ${capital:,.2f}")
    print(f"📊 Total P&L:        ${total_pnl:,.2f} ({total_pnl/initial_capital*100:+.2f}%)")
    print(f"\n📝 Total Trades:     {len(trades)} ({len(long_trades)} long, {len(short_trades)} short)")
    
    if vwap_trades:
        vwap_pnl = sum(t['pnl'] for t in vwap_trades)
        print(f"   VWAP Trades:      {len(vwap_trades)} (${vwap_pnl:+,.2f})")
    if mr_trades:
        mr_pnl = sum(t['pnl'] for t in mr_trades)
        print(f"   Mean Rev Trades:  {len(mr_trades)} (${mr_pnl:+,.2f})")
    
    print(f"✅ Winners:          {len(winners)}")
    print(f"❌ Losers:           {len(losers)}")
    print(f"🎯 Win Rate:         {win_rate:.1f}%")
    
    if winners:
        avg_win = sum(t['pnl'] for t in winners) / len(winners)
        print(f"💵 Avg Win:          ${avg_win:,.2f}")
    if losers:
        avg_loss = sum(t['pnl'] for t in losers) / len(losers)
        print(f"💸 Avg Loss:         ${avg_loss:,.2f}")
    
    # Show individual trades
    print("\n" + "-" * 85)
    print("📜 TRADE LOG")
    print("-" * 85)
    print(f"{'Date':<12} {'Side':<6} {'Strategy':<10} {'Entry $':<10} {'Exit $':<10} {'P&L $':<12} {'Reason'}")
    print("-" * 85)
    
    for t in trades:
        date = str(t['entry_time'])[:10]
        side = t.get('side', 'LONG')
        strat = t.get('strategy', 'VWAP')[:10]
        emoji = "✅" if t['pnl'] > 0 else "❌"
        print(f"{date:<12} {side:<6} {strat:<10} ${t['entry_price']:<9.2f} ${t['exit_price']:<9.2f} {emoji} ${t['pnl']:<10.2f} {t['exit_reason']}")
    
    print("\n" + "=" * 60)


if __name__ == "__main__":
    print("\n🤖 MULTI-STRATEGY BACKTEST (VWAP + Mean Reversion)\n")
    
    # Choose symbol to test (winners only)
    symbols = ['DKNG', 'JPM', 'SOFI', 'META', 'ARM', 'LLY', 'NVDA', 'RIVN', 'SHOP', 'AAPL', 'TSLA', 'HUBS']
    
    print("Watchlist:", ', '.join(symbols))
    symbol = input("Enter symbol to backtest (or press Enter for TSLA): ").strip().upper()
    
    if not symbol:
        symbol = 'TSLA'
    
    days = input("Enter number of days (or press Enter for 90): ").strip()
    days = int(days) if days else 90
    
    print("\nStrategy options: vwap, mean_reversion, both")
    strategy = input("Enter strategy (or press Enter for both): ").strip().lower()
    if not strategy:
        strategy = 'both'
    
    run_backtest(symbol, initial_capital=100000, days=days, strategy=strategy)
