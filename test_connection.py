"""
Connection Test Script
Verify Alpaca API connection before running the bot.
"""

import os
from dotenv import load_dotenv
from alpaca_trade_api.rest import REST


def test_connection():
    """Test Alpaca API connection and display account info."""
    # Load environment variables
    load_dotenv()
    
    api_key = os.getenv("ALPACA_API_KEY")
    secret_key = os.getenv("ALPACA_SECRET_KEY")
    base_url = os.getenv("ALPACA_BASE_URL", "https://paper-api.alpaca.markets")
    
    print("=" * 50)
    print("ALPACA CONNECTION TEST")
    print("=" * 50)
    
    if not api_key or not secret_key:
        print("❌ ERROR: API keys not found!")
        print("Make sure to create a .env file with:")
        print("  ALPACA_API_KEY=your_key")
        print("  ALPACA_SECRET_KEY=your_secret")
        return False
        
    print(f"📍 Endpoint: {base_url}")
    print(f"🔑 API Key: {api_key[:8]}...")
    print()
    
    try:
        # Initialize client
        api = REST(
            key_id=api_key,
            secret_key=secret_key,
            base_url=base_url,
        )
        
        # Get account info
        account = api.get_account()
        
        print("✅ CONNECTION SUCCESSFUL!")
        print()
        print("📊 ACCOUNT INFORMATION:")
        print(f"  Account ID: {account.id}")
        print(f"  Status: {account.status}")
        print(f"  Currency: {account.currency}")
        print(f"  Cash: ${float(account.cash):,.2f}")
        print(f"  Buying Power: ${float(account.buying_power):,.2f}")
        print(f"  Portfolio Value: ${float(account.portfolio_value):,.2f}")
        print(f"  Equity: ${float(account.equity):,.2f}")
        print()
        
        # Check market status
        clock = api.get_clock()
        print("🕐 MARKET STATUS:")
        print(f"  Is Open: {clock.is_open}")
        print(f"  Next Open: {clock.next_open}")
        print(f"  Next Close: {clock.next_close}")
        print()
        
        # Check trading status
        print("🔒 TRADING STATUS:")
        print(f"  Trading Blocked: {account.trading_blocked}")
        print(f"  Account Blocked: {account.account_blocked}")
        print(f"  Pattern Day Trader: {account.pattern_day_trader}")
        print()
        
        # Test data access
        print("📈 TESTING DATA ACCESS:")
        bars = api.get_bars("SPY", "1Day", limit=1).df
        if not bars.empty:
            print(f"  Latest SPY close: ${bars['close'].iloc[-1]:.2f}")
            print("  ✅ Data access working!")
        print()
        
        print("=" * 50)
        print("✅ ALL TESTS PASSED - Ready to trade!")
        print("=" * 50)
        return True
        
    except Exception as e:
        print(f"❌ CONNECTION FAILED: {e}")
        print()
        print("Troubleshooting:")
        print("1. Check that your API keys are correct")
        print("2. Make sure you're using paper trading keys with paper URL")
        print("3. Check your internet connection")
        return False


if __name__ == "__main__":
    test_connection()
