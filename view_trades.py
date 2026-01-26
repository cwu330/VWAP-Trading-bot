"""
Trade Viewer - View your trades and stats from the local database
Run: python view_trades.py
"""

import sqlite3
from datetime import datetime
from pathlib import Path


def view_trades():
    db_path = "storage/trades.db"
    
    if not Path(db_path).exists():
        print("❌ No database found yet. Run the bot first to create trades.")
        return
    
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    print("=" * 70)
    print("📊 TRADING BOT - TRADE VIEWER")
    print("=" * 70)
    
    # Check if tables exist
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row[0] for row in cursor.fetchall()]
    
    if 'trades' not in tables:
        print("❌ No trades table yet. Run the bot to start trading.")
        conn.close()
        return
    
    # ===== OPEN POSITIONS =====
    print("\n🟢 OPEN POSITIONS")
    print("-" * 70)
    cursor.execute("SELECT * FROM trades WHERE status = 'open' ORDER BY entry_time DESC")
    open_trades = cursor.fetchall()
    
    if open_trades:
        print(f"{'Symbol':<8} {'Side':<6} {'Qty':<8} {'Entry $':<12} {'Stop $':<12} {'Target $':<12}")
        print("-" * 70)
        for t in open_trades:
            print(f"{t['symbol']:<8} {t['side']:<6} {t['quantity']:<8} ${t['entry_price']:<11.2f} ${t['stop_loss']:<11.2f} ${t['take_profit']:<11.2f}")
    else:
        print("No open positions")
    
    # ===== RECENT CLOSED TRADES =====
    print("\n📜 RECENT CLOSED TRADES (Last 10)")
    print("-" * 70)
    cursor.execute("SELECT * FROM trades WHERE status = 'closed' ORDER BY exit_time DESC LIMIT 10")
    closed_trades = cursor.fetchall()
    
    if closed_trades:
        print(f"{'Symbol':<8} {'Side':<6} {'Entry $':<10} {'Exit $':<10} {'P&L $':<12} {'P&L %':<10} {'Date'}")
        print("-" * 70)
        for t in closed_trades:
            pnl = t['pnl'] or 0
            pnl_pct = (t['pnl_pct'] or 0) * 100
            emoji = "✅" if pnl >= 0 else "❌"
            exit_date = t['exit_time'][:10] if t['exit_time'] else "N/A"
            print(f"{t['symbol']:<8} {t['side']:<6} ${t['entry_price']:<9.2f} ${t['exit_price'] or 0:<9.2f} {emoji} ${pnl:<10.2f} {pnl_pct:<9.2f}% {exit_date}")
    else:
        print("No closed trades yet")
    
    # ===== STATISTICS =====
    print("\n📈 OVERALL STATISTICS")
    print("-" * 70)
    
    cursor.execute("SELECT COUNT(*) as total FROM trades WHERE status = 'closed'")
    total = cursor.fetchone()['total']
    
    cursor.execute("SELECT COUNT(*) as wins FROM trades WHERE status = 'closed' AND pnl > 0")
    wins = cursor.fetchone()['wins']
    
    cursor.execute("SELECT COUNT(*) as losses FROM trades WHERE status = 'closed' AND pnl < 0")
    losses = cursor.fetchone()['losses']
    
    cursor.execute("SELECT SUM(pnl) as total_pnl FROM trades WHERE status = 'closed'")
    total_pnl = cursor.fetchone()['total_pnl'] or 0
    
    cursor.execute("SELECT AVG(pnl) as avg_pnl FROM trades WHERE status = 'closed' AND pnl > 0")
    avg_win = cursor.fetchone()['avg_pnl'] or 0
    
    cursor.execute("SELECT AVG(pnl) as avg_pnl FROM trades WHERE status = 'closed' AND pnl < 0")
    avg_loss = cursor.fetchone()['avg_pnl'] or 0
    
    win_rate = (wins / total * 100) if total > 0 else 0
    
    print(f"Total Trades:    {total}")
    print(f"Winning Trades:  {wins}")
    print(f"Losing Trades:   {losses}")
    print(f"Win Rate:        {win_rate:.1f}%")
    print(f"Total P&L:       ${total_pnl:,.2f}")
    print(f"Avg Win:         ${avg_win:,.2f}")
    print(f"Avg Loss:        ${avg_loss:,.2f}")
    
    # ===== TODAY'S STATS =====
    print("\n📅 TODAY'S PERFORMANCE")
    print("-" * 70)
    
    today = datetime.now().strftime("%Y-%m-%d")
    cursor.execute(f"SELECT COUNT(*) as cnt, SUM(pnl) as pnl FROM trades WHERE date(entry_time) = '{today}'")
    today_stats = cursor.fetchone()
    
    print(f"Trades Today:    {today_stats['cnt'] or 0}")
    print(f"Today's P&L:     ${today_stats['pnl'] or 0:,.2f}")
    
    print("\n" + "=" * 70)
    conn.close()


if __name__ == "__main__":
    view_trades()
