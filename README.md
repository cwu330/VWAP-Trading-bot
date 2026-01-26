# 🤖 Algorithmic Trading Bot

A real-time automated trading bot using the **VWAP Reclaim Strategy** with Alpaca's API for paper and live trading.

![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)
![Trading](https://img.shields.io/badge/Trading-Alpaca-orange.svg)

---

## 📋 Table of Contents

- [Features](#-features)
- [Architecture](#-architecture)
- [Strategy](#-strategy-vwap-reclaim)
- [Installation](#-installation)
- [Configuration](#-configuration)
- [Usage](#-usage)
- [Risk Management](#-risk-management)
- [Project Structure](#-project-structure)
- [Monitoring](#-monitoring)
- [Disclaimer](#-disclaimer)

---

## ✨ Features

- **Real-time Data**: Live market data via Alpaca WebSocket
- **Automated Trading**: Fully automated buy/sell execution
- **Risk Management**: Position sizing, stop losses, daily limits
- **Bracket Orders**: Automatic stop loss and take profit
- **Backtesting**: Test strategies on historical data
- **SQLite Storage**: Local database for trade history
- **Discord/Slack Alerts**: Real-time notifications
- **Paper Trading**: Test with fake money before going live

---

## 🏗 Architecture

```
┌─────────────────────────┐
│   Market Data Provider  │
│  (Alpaca WebSocket)     │
└───────────┬─────────────┘
            │
┌───────────▼─────────────┐
│   Data Ingestion Layer  │
│   (Stream + Buffer)     │
└───────────┬─────────────┘
            │
┌───────────▼─────────────┐
│  Indicator Engine       │
│  (VWAP, EMA, RSI, ATR)  │
└───────────┬─────────────┘
            │
┌───────────▼─────────────┐
│  Strategy Engine        │
│  (VWAP Reclaim Rules)   │
└───────────┬─────────────┘
            │
┌───────────▼─────────────┐
│  Risk Management        │
│  (Position Sizing)      │
└───────────┬─────────────┘
            │
┌───────────▼─────────────┐
│  Order Execution        │
│  (Alpaca Bracket Orders)│
└───────────┬─────────────┘
            │
┌───────────▼─────────────┐
│  Trade Storage          │
│  (SQLite + Logs)        │
└─────────────────────────┘
```

---

## 📈 Strategy: VWAP Reclaim

The bot uses a **VWAP Reclaim** day trading strategy:

### Entry Conditions (ALL must be true):
| Condition | Description |
|-----------|-------------|
| VWAP Cross | Price crosses above VWAP |
| Volume | Volume > 1.5x 20-period average |
| RSI | RSI between 30-70 (not overbought/oversold) |
| EMA Alignment | Price > EMA(9) > EMA(21) |
| Time Window | 9:45-11:30 AM or 2:00-3:30 PM ET |

### Exit Conditions:
| Exit Type | Trigger |
|-----------|---------|
| Take Profit | Price reaches 2x ATR above entry |
| Stop Loss | Price drops 1x ATR below entry |
| EOD | Positions closed before market close |

### Risk/Reward: **1:2 ratio**

---

## 🚀 Installation

### Prerequisites
- Python 3.11+
- Alpaca account (paper or live)
- API keys from [Alpaca](https://alpaca.markets)

### Setup

1. **Clone the repository**
   ```bash
   git clone https://github.com/yourusername/trading-bot.git
   cd trading-bot
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment**
   ```bash
   cp .env.example .env
   ```
   
   Edit `.env` with your Alpaca API keys:
   ```
   ALPACA_API_KEY=your_api_key
   ALPACA_SECRET_KEY=your_secret_key
   ALPACA_BASE_URL=https://paper-api.alpaca.markets
   ```

4. **Test connection**
   ```bash
   python test_connection.py
   ```

---

## ⚙️ Configuration

### `config/strategy.yaml`
```yaml
strategy:
  watchlist:
    - NVDA
    - AAPL
    - MSFT
    - GOOGL
    - AMZN
    - META
    - TSLA
    - AMD
    - QQQ
    - SPY
```

### `config/risk.yaml`
```yaml
risk:
  capital:
    max_portfolio_risk: 0.02      # 2% total risk
    max_daily_loss: 0.05          # 5% max daily loss
    max_position_size: 0.10       # 10% max per position
  trade:
    max_risk_per_trade: 0.01      # 1% risk per trade
```

### `config/broker.yaml`
- Alpaca endpoints
- Data feed settings (IEX/SIP)
- Order defaults

---

## 🎮 Usage

### Start Live Trading
```bash
python main.py
```

### Run Backtest
```bash
python run_test_backtest.py
```

### View Trade History
```bash
python view_trades.py
```

### Test Connection
```bash
python test_connection.py
```

---

## 🛡 Risk Management

| Parameter | Default | Description |
|-----------|---------|-------------|
| Risk per Trade | 1% | Maximum loss per trade |
| Max Position Size | 10% | Maximum capital in one stock |
| Max Daily Loss | 5% | Stop trading after this loss |
| Max Open Positions | 5 | Maximum concurrent positions |
| Consecutive Loss Halt | 3 | Pause after 3 losses |

### Position Sizing Formula
```
Shares = (Account × Risk%) ÷ (Entry Price - Stop Loss)
```

---

## 📁 Project Structure

```
trading-bot/
│
├── main.py                 # Main entry point
├── test_connection.py      # API connection test
├── run_test_backtest.py    # Backtest runner
├── view_trades.py          # Trade viewer
├── requirements.txt        # Dependencies
├── .env.example            # Environment template
├── .gitignore              # Git ignore rules
│
├── config/
│   ├── broker.yaml         # Broker settings
│   ├── risk.yaml           # Risk parameters
│   └── strategy.yaml       # Strategy config
│
├── data/
│   ├── market_stream.py    # WebSocket streaming
│   └── indicators.py       # Technical indicators
│
├── strategy/
│   └── vwap_reclaim.py     # VWAP strategy logic
│
├── risk/
│   └── risk_manager.py     # Risk management
│
├── execution/
│   └── alpaca_client.py    # Order execution
│
├── backtest/
│   └── run_backtest.py     # Backtrader integration
│
├── storage/
│   └── trade_store.py      # SQLite storage
│
├── utils/
│   ├── alerts.py           # Discord/Slack alerts
│   └── logger.py           # Logging setup
│
└── logs/                   # Log files (gitignored)
```

---

## 📊 Monitoring

### Terminal Output
Real-time logs showing:
- Bar data received
- Signal generation
- Order execution
- P&L updates

### SQLite Database
Located at `storage/trades.db`:
- `trades` - All trade records
- `orders` - Order history
- `daily_metrics` - Daily performance

### Discord/Slack Alerts
Configure webhooks in `.env`:
```
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
```

---

## 🔧 Tech Stack

| Component | Technology |
|-----------|------------|
| Language | Python 3.11 |
| Broker API | Alpaca SDK |
| Data Streaming | WebSockets |
| Indicators | pandas, numpy, TA-Lib |
| Database | SQLite |
| Backtesting | Backtrader |
| Scheduling | APScheduler |
| Alerts | Slack SDK, Discord Webhook |

---

## ⚠️ Disclaimer

**This software is for educational purposes only. Use at your own risk.**

- Trading involves substantial risk of loss
- Past performance does not guarantee future results
- Paper trade extensively before using real money
- Never risk more than you can afford to lose
- The authors are not responsible for any financial losses

---

## 📄 License

MIT License - feel free to use and modify.

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Commit your changes
4. Push to the branch
5. Open a Pull Request

---

## 📞 Support

- Open an issue for bugs
- Star ⭐ the repo if you find it useful!
