"""
Alert System Module
Send notifications via Slack and Discord.
"""

import os
from typing import Optional
import requests
from loguru import logger

try:
    from slack_sdk.webhook import WebhookClient
    SLACK_AVAILABLE = True
except ImportError:
    SLACK_AVAILABLE = False

try:
    from discord_webhook import DiscordWebhook, DiscordEmbed
    DISCORD_AVAILABLE = True
except ImportError:
    DISCORD_AVAILABLE = False


class AlertManager:
    """
    Alert manager for trading notifications.
    Supports Slack and Discord webhooks.
    """
    
    def __init__(
        self,
        slack_webhook_url: str = None,
        discord_webhook_url: str = None
    ):
        self.slack_url = slack_webhook_url or os.getenv("SLACK_WEBHOOK_URL")
        self.discord_url = discord_webhook_url or os.getenv("DISCORD_WEBHOOK_URL")
        
        self._slack_client = None
        if self.slack_url and SLACK_AVAILABLE:
            self._slack_client = WebhookClient(self.slack_url)
            
    def send_trade_alert(
        self,
        symbol: str,
        side: str,
        price: float,
        quantity: int,
        stop_loss: float = None,
        take_profit: float = None
    ):
        """Send alert for a new trade."""
        emoji = "🟢" if side.lower() == "buy" else "🔴"
        
        message = f"""
{emoji} **NEW TRADE**
**Symbol:** {symbol}
**Side:** {side.upper()}
**Price:** ${price:.2f}
**Quantity:** {quantity}
"""
        if stop_loss:
            message += f"**Stop Loss:** ${stop_loss:.2f}\n"
        if take_profit:
            message += f"**Take Profit:** ${take_profit:.2f}\n"
            
        self._send_slack(message)
        self._send_discord(
            title=f"{emoji} New Trade: {side.upper()} {symbol}",
            description=message,
            color="00ff00" if side.lower() == "buy" else "ff0000"
        )
        
    def send_close_alert(
        self,
        symbol: str,
        side: str,
        entry_price: float,
        exit_price: float,
        pnl: float,
        pnl_pct: float
    ):
        """Send alert for a closed trade."""
        emoji = "💰" if pnl >= 0 else "💸"
        color = "00ff00" if pnl >= 0 else "ff0000"
        
        message = f"""
{emoji} **TRADE CLOSED**
**Symbol:** {symbol}
**Side:** {side.upper()}
**Entry:** ${entry_price:.2f}
**Exit:** ${exit_price:.2f}
**PnL:** ${pnl:.2f} ({pnl_pct:.2%})
"""
        
        self._send_slack(message)
        self._send_discord(
            title=f"{emoji} Trade Closed: {symbol}",
            description=message,
            color=color
        )
        
    def send_risk_alert(self, message: str, severity: str = "warning"):
        """Send risk management alert."""
        emoji_map = {
            "info": "ℹ️",
            "warning": "⚠️",
            "critical": "🚨"
        }
        color_map = {
            "info": "0000ff",
            "warning": "ffff00",
            "critical": "ff0000"
        }
        
        emoji = emoji_map.get(severity, "⚠️")
        color = color_map.get(severity, "ffff00")
        
        full_message = f"{emoji} **RISK ALERT**\n{message}"
        
        self._send_slack(full_message)
        self._send_discord(
            title=f"{emoji} Risk Alert",
            description=message,
            color=color
        )
        
    def send_daily_summary(
        self,
        date: str,
        pnl: float,
        total_trades: int,
        winning_trades: int,
        win_rate: float
    ):
        """Send daily trading summary."""
        emoji = "📈" if pnl >= 0 else "📉"
        
        message = f"""
{emoji} **DAILY SUMMARY - {date}**
**Total PnL:** ${pnl:.2f}
**Trades:** {total_trades}
**Winners:** {winning_trades}
**Win Rate:** {win_rate:.1%}
"""
        
        self._send_slack(message)
        self._send_discord(
            title=f"{emoji} Daily Summary - {date}",
            description=message,
            color="00ff00" if pnl >= 0 else "ff0000"
        )
        
    def send_error(self, error_message: str):
        """Send error notification."""
        message = f"🚨 **ERROR**\n```{error_message}```"
        
        self._send_slack(message)
        self._send_discord(
            title="🚨 Error",
            description=f"```{error_message}```",
            color="ff0000"
        )
        
    def _send_slack(self, message: str):
        """Send message to Slack."""
        if not self._slack_client:
            return
            
        try:
            response = self._slack_client.send(text=message)
            if response.status_code != 200:
                logger.error(f"Slack alert failed: {response.body}")
        except Exception as e:
            logger.error(f"Slack alert error: {e}")
            
    def _send_discord(
        self,
        title: str,
        description: str,
        color: str = "00ff00"
    ):
        """Send message to Discord."""
        if not self.discord_url or not DISCORD_AVAILABLE:
            return
            
        try:
            webhook = DiscordWebhook(url=self.discord_url)
            embed = DiscordEmbed(
                title=title,
                description=description,
                color=color
            )
            webhook.add_embed(embed)
            webhook.execute()
        except Exception as e:
            logger.error(f"Discord alert error: {e}")
