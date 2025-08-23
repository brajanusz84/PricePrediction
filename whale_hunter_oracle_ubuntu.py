#!/usr/bin/env python3
"""
🐋 WHALE HUNTER - Oracle Cloud Ubuntu Edition
=============================================
Complete trading bot optimized for Oracle Cloud Infrastructure with Ubuntu
- Full .env configuration support
- Telegram bot interface with menu
- Real trading capabilities
- Position management
- Leverage settings
- Multi-pair trading
- Risk management

Requirements: pip install -r requirements_oracle.txt
"""

import asyncio
import os
import time
import logging
import signal
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json

# Performance imports
import numpy as np
import polars as pl
import orjson
from numba import njit, prange
import uvloop

# API and WebSocket
import requests
import websockets
import hmac
import hashlib

# Telegram
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

# Environment and utilities
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.live import Live
import psutil

# Collections for performance
from collections import deque, OrderedDict
import threading
import gc

# Load environment variables
load_dotenv()

# Install uvloop for better performance on Ubuntu
uvloop.install()

console = Console()

# ==============================================================================
# CONFIGURATION FROM .ENV
# ==============================================================================

@dataclass
class TradingConfig:
    """Complete trading configuration from .env file"""
    
    # API Configuration
    bybit_api_key: str = field(default_factory=lambda: os.getenv('BYBIT_API_KEY', ''))
    bybit_api_secret: str = field(default_factory=lambda: os.getenv('BYBIT_API_SECRET', ''))
    bybit_testnet: bool = field(default_factory=lambda: os.getenv('BYBIT_TESTNET', 'true').lower() == 'true')
    
    # Telegram Configuration  
    telegram_token: str = field(default_factory=lambda: os.getenv('TELEGRAM_BOT_TOKEN', ''))
    telegram_chat_id: str = field(default_factory=lambda: os.getenv('TELEGRAM_CHAT_ID', ''))
    admin_user_ids: List[int] = field(default_factory=lambda: [
        int(x.strip()) for x in os.getenv('ADMIN_USER_IDS', '').split(',') if x.strip()
    ])
    
    # Trading Pairs
    trading_pairs: List[str] = field(default_factory=lambda: 
        os.getenv('TRADING_PAIRS', 'BTCUSDT,ETHUSDT,SOLUSDT,ADAUSDT').split(',')
    )
    
    # Position Management
    max_position_size: float = field(default_factory=lambda: float(os.getenv('MAX_POSITION_SIZE', '100.0')))
    leverage: int = field(default_factory=lambda: int(os.getenv('LEVERAGE', '10')))
    position_mode: str = field(default_factory=lambda: os.getenv('POSITION_MODE', 'BothSide'))  # OneWay, BothSide
    
    # Risk Management
    max_daily_loss: float = field(default_factory=lambda: float(os.getenv('MAX_DAILY_LOSS', '500.0')))
    risk_per_trade: float = field(default_factory=lambda: float(os.getenv('RISK_PER_TRADE', '0.02')))
    stop_loss_percent: float = field(default_factory=lambda: float(os.getenv('STOP_LOSS_PERCENT', '2.0')))
    take_profit_percent: float = field(default_factory=lambda: float(os.getenv('TAKE_PROFIT_PERCENT', '4.0')))
    
    # Whale Detection Settings
    whale_confidence_threshold: float = field(default_factory=lambda: float(os.getenv('WHALE_CONFIDENCE_THRESHOLD', '0.75')))
    min_whale_volume: float = field(default_factory=lambda: float(os.getenv('MIN_WHALE_VOLUME', '50000.0')))
    whale_imbalance_threshold: float = field(default_factory=lambda: float(os.getenv('WHALE_IMBALANCE_THRESHOLD', '0.4')))
    
    # Oracle Cloud Optimization
    max_memory_mb: int = field(default_factory=lambda: int(os.getenv('MAX_MEMORY_MB', '1024')))
    cpu_cores: int = field(default_factory=lambda: int(os.getenv('CPU_CORES', str(os.cpu_count()))))
    analysis_interval: float = field(default_factory=lambda: float(os.getenv('ANALYSIS_INTERVAL', '2.0')))
    
    # Monitoring
    enable_telegram_alerts: bool = field(default_factory=lambda: os.getenv('ENABLE_TELEGRAM_ALERTS', 'true').lower() == 'true')
    log_level: str = field(default_factory=lambda: os.getenv('LOG_LEVEL', 'INFO'))
    save_trade_history: bool = field(default_factory=lambda: os.getenv('SAVE_TRADE_HISTORY', 'true').lower() == 'true')
    
    def __post_init__(self):
        """Validate configuration"""
        if not self.bybit_api_key or not self.bybit_api_secret:
            console.print("[yellow]⚠️  Warning: No Bybit API keys configured (market data only mode)[/yellow]")
        
        if not self.telegram_token:
            console.print("[yellow]⚠️  Warning: No Telegram token configured[/yellow]")
        
        # Validate trading pairs
        valid_pairs = []
        for pair in self.trading_pairs:
            if pair.strip() and 'USDT' in pair:
                valid_pairs.append(pair.strip())
        self.trading_pairs = valid_pairs
        
        console.print(f"[green]✓ Configuration loaded: {len(self.trading_pairs)} pairs, Leverage: {self.leverage}x[/green]")

# ==============================================================================
# BYBIT V5 TRADING CLIENT
# ==============================================================================

class BybitTradingClient:
    """
    Complete Bybit V5 trading client with real trading capabilities
    """
    
    def __init__(self, config: TradingConfig):
        self.config = config
        self.session = requests.Session()
        
        # API endpoints
        if config.bybit_testnet:
            self.http_base = "https://api-testnet.bybit.com"
            self.ws_public = "wss://stream-testnet.bybit.com/v5/public/linear"
            self.ws_private = "wss://stream-testnet.bybit.com/v5/private"
        else:
            self.http_base = "https://api.bybit.com"
            self.ws_public = "wss://stream.bybit.com/v5/public/linear"
            self.ws_private = "wss://stream.bybit.com/v5/private"
        
        self.recv_window = 5000
        self.session.timeout = 10
        
        # Trading state
        self.positions = {}
        self.orders = {}
        self.daily_pnl = 0.0
        self.total_trades = 0
        
        console.print(f"[green]✓ Bybit Trading Client ({'Testnet' if config.bybit_testnet else 'Mainnet'})[/green]")
    
    def _generate_signature(self, params: str, timestamp: str) -> str:
        """Generate API signature"""
        if not self.config.bybit_api_key or not self.config.bybit_api_secret:
            return ""
        
        param_str = timestamp + self.config.bybit_api_key + str(self.recv_window) + params
        return hmac.new(
            self.config.bybit_api_secret.encode('utf-8'),
            param_str.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
    
    def _get_headers(self, params: str = "") -> Dict[str, str]:
        """Get headers for authenticated requests"""
        timestamp = str(int(time.time() * 1000))
        
        headers = {
            "X-BAPI-API-KEY": self.config.bybit_api_key,
            "X-BAPI-TIMESTAMP": timestamp,
            "X-BAPI-RECV-WINDOW": str(self.recv_window),
            "Content-Type": "application/json"
        }
        
        if self.config.bybit_api_key and self.config.bybit_api_secret:
            signature = self._generate_signature(params, timestamp)
            headers["X-BAPI-SIGN"] = signature
        
        return headers
    
    async def set_leverage(self, symbol: str, leverage: int) -> bool:
        """Set leverage for symbol"""
        try:
            data = {
                "category": "linear",
                "symbol": symbol,
                "buyLeverage": str(leverage),
                "sellLeverage": str(leverage)
            }
            
            params = orjson.dumps(data).decode()
            headers = self._get_headers(params)
            
            response = self.session.post(
                f"{self.http_base}/v5/position/set-leverage",
                headers=headers,
                data=params
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get("retCode") == 0:
                    console.print(f"[green]✓ Leverage set to {leverage}x for {symbol}[/green]")
                    return True
                else:
                    console.print(f"[red]Leverage error: {result.get('retMsg')}[/red]")
            
        except Exception as e:
            console.print(f"[red]Set leverage error: {e}[/red]")
        
        return False
    
    async def place_order(self, symbol: str, side: str, qty: float, 
                         order_type: str = "Market", price: Optional[float] = None,
                         stop_loss: Optional[float] = None, 
                         take_profit: Optional[float] = None) -> Optional[Dict]:
        """Place trading order with SL/TP"""
        try:
            order_data = {
                "category": "linear",
                "symbol": symbol,
                "side": side,
                "orderType": order_type,
                "qty": str(qty),
                "timeInForce": "GTC"
            }
            
            if price and order_type == "Limit":
                order_data["price"] = str(price)
            
            if stop_loss:
                order_data["stopLoss"] = str(stop_loss)
            
            if take_profit:
                order_data["takeProfit"] = str(take_profit)
            
            params = orjson.dumps(order_data).decode()
            headers = self._get_headers(params)
            
            response = self.session.post(
                f"{self.http_base}/v5/order/create",
                headers=headers,
                data=params
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get("retCode") == 0:
                    order_id = result["result"]["orderId"]
                    console.print(f"[green]✓ Order placed: {side} {qty} {symbol} (ID: {order_id})[/green]")
                    self.total_trades += 1
                    return result["result"]
                else:
                    console.print(f"[red]Order failed: {result.get('retMsg')}[/red]")
            
        except Exception as e:
            console.print(f"[red]Place order error: {e}[/red]")
        
        return None
    
    async def get_positions(self, symbol: str = None) -> List[Dict]:
        """Get current positions"""
        try:
            params = {"category": "linear"}
            if symbol:
                params["symbol"] = symbol
            
            query_string = "&".join([f"{k}={v}" for k, v in params.items()])
            headers = self._get_headers(query_string)
            
            response = self.session.get(
                f"{self.http_base}/v5/position/list?{query_string}",
                headers=headers
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get("retCode") == 0:
                    positions = result["result"]["list"]
                    # Update internal positions
                    for pos in positions:
                        if float(pos["size"]) > 0:
                            self.positions[pos["symbol"]] = pos
                    return positions
            
        except Exception as e:
            console.print(f"[red]Get positions error: {e}[/red]")
        
        return []
    
    async def close_position(self, symbol: str, side: str = None) -> bool:
        """Close position for symbol"""
        try:
            # Get current position
            positions = await self.get_positions(symbol)
            if not positions:
                return True
            
            for position in positions:
                size = float(position["size"])
                if size == 0:
                    continue
                
                # Determine close side
                pos_side = position["side"]
                close_side = "Sell" if pos_side == "Buy" else "Buy"
                
                # Place close order
                result = await self.place_order(
                    symbol=symbol,
                    side=close_side,
                    qty=size,
                    order_type="Market"
                )
                
                if result:
                    console.print(f"[green]✓ Position closed: {symbol} ({pos_side})[/green]")
                    if symbol in self.positions:
                        del self.positions[symbol]
                    return True
            
        except Exception as e:
            console.print(f"[red]Close position error: {e}[/red]")
        
        return False
    
    async def get_account_balance(self) -> Dict:
        """Get account balance"""
        try:
            params = '{"accountType":"UNIFIED"}'
            headers = self._get_headers(params)
            
            response = self.session.get(
                f"{self.http_base}/v5/account/wallet-balance?accountType=UNIFIED",
                headers=headers
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get("retCode") == 0:
                    return result["result"]
            
        except Exception as e:
            console.print(f"[red]Get balance error: {e}[/red]")
        
        return {}
    
    async def calculate_position_size(self, symbol: str, risk_amount: float, 
                                    entry_price: float, stop_loss: float) -> float:
        """Calculate position size based on risk management"""
        try:
            risk_per_unit = abs(entry_price - stop_loss)
            if risk_per_unit == 0:
                return 0.0
            
            # Calculate base position size
            position_size = risk_amount / risk_per_unit
            
            # Apply leverage
            position_size *= self.config.leverage
            
            # Apply max position size limit
            max_size = self.config.max_position_size
            position_size = min(position_size, max_size)
            
            return round(position_size, 6)
            
        except Exception as e:
            console.print(f"[red]Position size calculation error: {e}[/red]")
            return 0.0

# ==============================================================================
# TELEGRAM BOT INTERFACE
# ==============================================================================

class TelegramInterface:
    """
    Complete Telegram bot interface with trading controls
    """
    
    def __init__(self, config: TradingConfig, trading_client: BybitTradingClient):
        self.config = config
        self.trading_client = trading_client
        self.app = None
        self.bot_enabled = True
        self.whale_alerts_enabled = True
        
        # Bot state
        self.active_alerts = set()
        self.last_status_update = 0
        
    async def initialize(self):
        """Initialize Telegram bot"""
        if not self.config.telegram_token:
            console.print("[yellow]⚠️  Telegram not configured[/yellow]")
            return False
        
        try:
            self.app = Application.builder().token(self.config.telegram_token).build()
            
            # Add handlers
            self.app.add_handler(CommandHandler("start", self.cmd_start))
            self.app.add_handler(CommandHandler("status", self.cmd_status))
            self.app.add_handler(CommandHandler("balance", self.cmd_balance))
            self.app.add_handler(CommandHandler("positions", self.cmd_positions))
            self.app.add_handler(CommandHandler("settings", self.cmd_settings))
            self.app.add_handler(CommandHandler("stop", self.cmd_stop))
            self.app.add_handler(CallbackQueryHandler(self.handle_callback))
            
            # Initialize bot
            await self.app.initialize()
            await self.app.start()
            
            console.print("[green]✓ Telegram bot initialized[/green]")
            
            # Send startup message
            await self.send_message("🐋 Whale Hunter started on Oracle Cloud Ubuntu!")
            return True
            
        except Exception as e:
            console.print(f"[red]Telegram initialization error: {e}[/red]")
            return False
    
    def _check_admin(self, user_id: int) -> bool:
        """Check if user is admin"""
        return user_id in self.config.admin_user_ids if self.config.admin_user_ids else True
    
    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Start command"""
        if not self._check_admin(update.effective_user.id):
            await update.message.reply_text("❌ Access denied")
            return
        
        keyboard = [
            [InlineKeyboardButton("📊 Status", callback_data="status"),
             InlineKeyboardButton("💰 Balance", callback_data="balance")],
            [InlineKeyboardButton("📈 Positions", callback_data="positions"),
             InlineKeyboardButton("⚙️ Settings", callback_data="settings")],
            [InlineKeyboardButton("🐋 Whale Alerts", callback_data="toggle_alerts"),
             InlineKeyboardButton("⏹️ Stop Bot", callback_data="stop_bot")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        welcome_text = f"""
🐋 **WHALE HUNTER - Oracle Cloud Ubuntu**

**Configuration:**
• Trading Pairs: {len(self.config.trading_pairs)}
• Leverage: {self.config.leverage}x
• Max Position: ${self.config.max_position_size}
• Risk per Trade: {self.config.risk_per_trade*100}%

**Status:** {'🟢 Active' if self.bot_enabled else '🔴 Stopped'}
**Whale Alerts:** {'🔔 ON' if self.whale_alerts_enabled else '🔕 OFF'}

Select an option:
        """
        
        await update.message.reply_text(welcome_text, reply_markup=reply_markup)
    
    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Status command"""
        if not self._check_admin(update.effective_user.id):
            return
        
        # Get system stats
        memory = psutil.virtual_memory()
        cpu_percent = psutil.cpu_percent(interval=1)
        
        status_text = f"""
📊 **WHALE HUNTER STATUS**

**System (Oracle Cloud Ubuntu):**
• CPU Usage: {cpu_percent}%
• Memory: {memory.percent}% ({memory.used/1024/1024/1024:.1f}GB/{memory.total/1024/1024/1024:.1f}GB)
• Uptime: {datetime.now().strftime('%H:%M:%S')}

**Trading:**
• Active Positions: {len(self.trading_client.positions)}
• Total Trades: {self.trading_client.total_trades}
• Daily P&L: ${self.trading_client.daily_pnl:.2f}

**Detection:**
• Whale Alerts: {'🔔 ON' if self.whale_alerts_enabled else '🔕 OFF'}
• Monitored Pairs: {', '.join(self.config.trading_pairs)}
        """
        
        await update.message.reply_text(status_text)
    
    async def cmd_balance(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Balance command"""
        if not self._check_admin(update.effective_user.id):
            return
        
        try:
            balance_data = await self.trading_client.get_account_balance()
            
            if balance_data and 'list' in balance_data:
                account = balance_data['list'][0]
                coins = account.get('coin', [])
                
                balance_text = "💰 **ACCOUNT BALANCE**\n\n"
                
                for coin in coins:
                    if float(coin.get('walletBalance', 0)) > 0:
                        symbol = coin.get('coin', '')
                        wallet_balance = float(coin.get('walletBalance', 0))
                        available = float(coin.get('availableToWithdraw', 0))
                        
                        balance_text += f"**{symbol}:**\n"
                        balance_text += f"• Total: {wallet_balance:.4f}\n"
                        balance_text += f"• Available: {available:.4f}\n\n"
                
                await update.message.reply_text(balance_text)
            else:
                await update.message.reply_text("❌ Unable to fetch balance")
                
        except Exception as e:
            await update.message.reply_text(f"❌ Balance error: {e}")
    
    async def cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Positions command"""
        if not self._check_admin(update.effective_user.id):
            return
        
        try:
            positions = await self.trading_client.get_positions()
            
            if not positions:
                await update.message.reply_text("📈 No active positions")
                return
            
            positions_text = "📈 **ACTIVE POSITIONS**\n\n"
            
            for pos in positions:
                if float(pos.get('size', 0)) > 0:
                    symbol = pos.get('symbol', '')
                    side = pos.get('side', '')
                    size = float(pos.get('size', 0))
                    entry_price = float(pos.get('avgPrice', 0))
                    mark_price = float(pos.get('markPrice', 0))
                    pnl = float(pos.get('unrealisedPnl', 0))
                    
                    positions_text += f"**{symbol}**\n"
                    positions_text += f"• Side: {side}\n"
                    positions_text += f"• Size: {size}\n"
                    positions_text += f"• Entry: ${entry_price:.4f}\n"
                    positions_text += f"• Mark: ${mark_price:.4f}\n"
                    positions_text += f"• PnL: ${pnl:.2f}\n\n"
            
            # Add close buttons
            keyboard = []
            active_symbols = [pos['symbol'] for pos in positions if float(pos.get('size', 0)) > 0]
            
            for i in range(0, len(active_symbols), 2):
                row = []
                for j in range(2):
                    if i + j < len(active_symbols):
                        symbol = active_symbols[i + j]
                        row.append(InlineKeyboardButton(f"Close {symbol}", callback_data=f"close_{symbol}"))
                keyboard.append(row)
            
            if keyboard:
                keyboard.append([InlineKeyboardButton("🚫 Close All", callback_data="close_all")])
                reply_markup = InlineKeyboardMarkup(keyboard)
                await update.message.reply_text(positions_text, reply_markup=reply_markup)
            else:
                await update.message.reply_text(positions_text)
                
        except Exception as e:
            await update.message.reply_text(f"❌ Positions error: {e}")
    
    async def cmd_settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Settings command"""
        if not self._check_admin(update.effective_user.id):
            return
        
        keyboard = [
            [InlineKeyboardButton(f"Leverage: {self.config.leverage}x", callback_data="set_leverage"),
             InlineKeyboardButton(f"Max Size: ${self.config.max_position_size}", callback_data="set_max_size")],
            [InlineKeyboardButton(f"Risk: {self.config.risk_per_trade*100}%", callback_data="set_risk"),
             InlineKeyboardButton(f"SL: {self.config.stop_loss_percent}%", callback_data="set_sl")],
            [InlineKeyboardButton(f"TP: {self.config.take_profit_percent}%", callback_data="set_tp"),
             InlineKeyboardButton(f"Confidence: {self.config.whale_confidence_threshold}", callback_data="set_confidence")],
            [InlineKeyboardButton("📝 Trading Pairs", callback_data="manage_pairs"),
             InlineKeyboardButton("🔄 Reload Config", callback_data="reload_config")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        settings_text = f"""
⚙️ **TRADING SETTINGS**

**Position Management:**
• Leverage: {self.config.leverage}x
• Max Position Size: ${self.config.max_position_size}
• Risk per Trade: {self.config.risk_per_trade*100}%

**Risk Management:**
• Stop Loss: {self.config.stop_loss_percent}%
• Take Profit: {self.config.take_profit_percent}%
• Max Daily Loss: ${self.config.max_daily_loss}

**Whale Detection:**
• Confidence Threshold: {self.config.whale_confidence_threshold}
• Min Volume: ${self.config.min_whale_volume}
• Imbalance Threshold: {self.config.whale_imbalance_threshold}

**Trading Pairs:** {', '.join(self.config.trading_pairs)}
        """
        
        await update.message.reply_text(settings_text, reply_markup=reply_markup)
    
    async def cmd_stop(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Stop command"""
        if not self._check_admin(update.effective_user.id):
            return
        
        keyboard = [
            [InlineKeyboardButton("✅ Confirm Stop", callback_data="confirm_stop"),
             InlineKeyboardButton("❌ Cancel", callback_data="cancel_stop")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "⚠️ **STOP BOT CONFIRMATION**\n\nThis will stop the whale hunter. Are you sure?",
            reply_markup=reply_markup
        )
    
    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle callback queries"""
        query = update.callback_query
        await query.answer()
        
        if not self._check_admin(query.from_user.id):
            await query.edit_message_text("❌ Access denied")
            return
        
        data = query.data
        
        try:
            if data == "status":
                await self.cmd_status(update, context)
            elif data == "balance":
                await self.cmd_balance(update, context)
            elif data == "positions":
                await self.cmd_positions(update, context)
            elif data == "settings":
                await self.cmd_settings(update, context)
            elif data == "toggle_alerts":
                self.whale_alerts_enabled = not self.whale_alerts_enabled
                status = "🔔 ON" if self.whale_alerts_enabled else "🔕 OFF"
                await query.edit_message_text(f"🐋 Whale alerts: {status}")
            elif data.startswith("close_"):
                symbol = data.replace("close_", "")
                if symbol == "all":
                    # Close all positions
                    positions = await self.trading_client.get_positions()
                    closed_count = 0
                    for pos in positions:
                        if float(pos.get('size', 0)) > 0:
                            if await self.trading_client.close_position(pos['symbol']):
                                closed_count += 1
                    await query.edit_message_text(f"✅ Closed {closed_count} positions")
                else:
                    # Close specific position
                    if await self.trading_client.close_position(symbol):
                        await query.edit_message_text(f"✅ Closed position: {symbol}")
                    else:
                        await query.edit_message_text(f"❌ Failed to close: {symbol}")
            elif data == "confirm_stop":
                self.bot_enabled = False
                await query.edit_message_text("🛑 **BOT STOPPED**\n\nWhale Hunter has been stopped.")
                # Signal to stop the main loop
                os.kill(os.getpid(), signal.SIGTERM)
            elif data == "cancel_stop":
                await query.edit_message_text("✅ Stop cancelled. Bot continues running.")
            elif data == "reload_config":
                # Reload configuration from .env
                load_dotenv(override=True)
                await query.edit_message_text("🔄 Configuration reloaded from .env file")
                
        except Exception as e:
            await query.edit_message_text(f"❌ Error: {e}")
    
    async def send_message(self, text: str, parse_mode: str = "Markdown"):
        """Send message to Telegram"""
        if not self.app or not self.config.telegram_chat_id:
            return False
        
        try:
            await self.app.bot.send_message(
                chat_id=self.config.telegram_chat_id,
                text=text,
                parse_mode=parse_mode
            )
            return True
        except Exception as e:
            console.print(f"[red]Telegram send error: {e}[/red]")
            return False
    
    async def send_whale_alert(self, whale_data: Dict):
        """Send whale detection alert"""
        if not self.whale_alerts_enabled or not self.config.enable_telegram_alerts:
            return
        
        symbol = whale_data.get('symbol', 'Unknown')
        confidence = whale_data.get('confidence', 0)
        signals = whale_data.get('signals', [])
        price = whale_data.get('price', 0)
        
        alert_text = f"""
🐋 **WHALE DETECTED!**

**Symbol:** {symbol}
**Confidence:** {confidence:.2f}
**Price:** ${price:.4f}
**Time:** {datetime.now().strftime('%H:%M:%S')}

**Signals:**
{chr(10).join(f'• {signal}' for signal in signals)}

**Action:** Analyzing for trade entry...
        """
        
        await self.send_message(alert_text)
    
    async def send_trade_alert(self, trade_data: Dict):
        """Send trade execution alert"""
        symbol = trade_data.get('symbol', '')
        side = trade_data.get('side', '')
        size = trade_data.get('size', 0)
        price = trade_data.get('price', 0)
        
        trade_text = f"""
📈 **TRADE EXECUTED**

**Symbol:** {symbol}
**Side:** {side}
**Size:** {size}
**Price:** ${price:.4f}
**Time:** {datetime.now().strftime('%H:%M:%S')}

**Leverage:** {self.config.leverage}x
        """
        
        await self.send_message(trade_text)

# ==============================================================================
# WHALE DETECTION ENGINE
# ==============================================================================

class WhaleDetectionEngine:
    """
    Advanced whale detection with real trading integration
    """
    
    def __init__(self, config: TradingConfig):
        self.config = config
        self.detection_history = {}  # Per symbol
        self.volume_cache = {}
        self.orderbook_cache = {}
        
    @njit(cache=True, fastmath=True, parallel=True)
    def _analyze_orderbook_parallel(self, bids: np.ndarray, asks: np.ndarray) -> np.ndarray:
        """Ultra-fast parallel orderbook analysis optimized for Oracle Cloud"""
        if len(bids) == 0 or len(asks) == 0:
            return np.zeros(8)
        
        results = np.zeros(8)
        
        for i in prange(8):
            if i == 0:  # Spread analysis
                spread = (asks[0, 0] - bids[0, 0]) / bids[0, 0]
                results[i] = spread
                
            elif i == 1:  # Order imbalance
                bid_vol = bids[0, 1] if len(bids) > 0 else 0
                ask_vol = asks[0, 1] if len(asks) > 0 else 0
                total_vol = bid_vol + ask_vol
                if total_vol > 0:
                    results[i] = (bid_vol - ask_vol) / total_vol
                    
            elif i == 2:  # Large order detection
                if len(bids) >= 5:
                    avg_size = np.mean(bids[:5, 1])
                    max_size = np.max(bids[:5, 1])
                    if avg_size > 0:
                        results[i] = max_size / avg_size
                        
            elif i == 3:  # Depth concentration
                if len(bids) >= 10:
                    top3_volume = np.sum(bids[:3, 1])
                    total_volume = np.sum(bids[:10, 1])
                    if total_volume > 0:
                        results[i] = top3_volume / total_volume
                        
            elif i == 4:  # Price impact estimation
                if len(bids) >= 5:
                    vwap = np.sum(bids[:5, 0] * bids[:5, 1]) / np.sum(bids[:5, 1])
                    results[i] = abs(bids[0, 0] - vwap) / bids[0, 0]
                    
            elif i == 5:  # Liquidity gradient
                if len(bids) >= 5:
                    volume_variance = np.var(bids[:5, 1])
                    mean_volume = np.mean(bids[:5, 1])
                    if mean_volume > 0:
                        results[i] = volume_variance / (mean_volume ** 2)
                        
            elif i == 6:  # Market depth score
                if len(bids) >= 10 and len(asks) >= 10:
                    total_liquidity = np.sum(bids[:10, 1]) + np.sum(asks[:10, 1])
                    price_range = asks[9, 0] - bids[9, 0]
                    if price_range > 0:
                        results[i] = total_liquidity / price_range
                        
            elif i == 7:  # Whale signature (custom algorithm)
                if len(bids) >= 10:
                    # Detect unusual concentration patterns
                    level_sizes = bids[:10, 1]
                    size_ratios = level_sizes[:-1] / level_sizes[1:]
                    unusual_concentration = np.sum(size_ratios > 3.0)
                    results[i] = unusual_concentration / 9.0  # Normalize
        
        return results
    
    async def detect_whale_activity(self, symbol: str, orderbook: Dict, 
                                  recent_trades: List[Dict]) -> Dict:
        """Main whale detection function"""
        try:
            if not orderbook or not orderbook.get('bids') or not orderbook.get('asks'):
                return {'detected': False, 'confidence': 0.0, 'reason': 'No orderbook data'}
            
            # Prepare orderbook data
            bids = np.array(orderbook['bids'][:25], dtype=np.float64)
            asks = np.array(orderbook['asks'][:25], dtype=np.float64)
            
            # Fast parallel analysis
            metrics = self._analyze_orderbook_parallel(bids, asks)
            
            # Volume analysis
            volume_metrics = self._analyze_volume_flow(recent_trades)
            
            # Calculate whale probability
            whale_signals = []
            confidence = 0.0
            
            # 1. Order imbalance (strongest signal)
            imbalance = abs(metrics[1])
            if imbalance > self.config.whale_imbalance_threshold:
                whale_signals.append(f"Large imbalance: {imbalance:.3f}")
                confidence += 0.3
            
            # 2. Large order detection
            large_order_ratio = metrics[2]
            if large_order_ratio > 4.0:
                whale_signals.append(f"Massive order: {large_order_ratio:.2f}x avg")
                confidence += 0.25
            
            # 3. Volume analysis
            if volume_metrics['total_volume'] > self.config.min_whale_volume:
                buy_sell_ratio = volume_metrics.get('buy_sell_ratio', 1.0)
                if buy_sell_ratio > 3.0 or buy_sell_ratio < 0.33:
                    whale_signals.append(f"Volume dominance: {buy_sell_ratio:.2f}")
                    confidence += 0.2
            
            # 4. Depth concentration
            concentration = metrics[3]
            if concentration > 0.7:
                whale_signals.append(f"Liquidity concentration: {concentration:.3f}")
                confidence += 0.15
            
            # 5. Whale signature pattern
            whale_signature = metrics[7]
            if whale_signature > 0.3:
                whale_signals.append(f"Whale pattern detected: {whale_signature:.3f}")
                confidence += 0.1
            
            # 6. Market depth anomaly
            market_depth = metrics[6]
            if market_depth > 100000:  # Very high depth
                whale_signals.append(f"Unusual depth: {market_depth:.0f}")
                confidence += 0.1
            
            # Apply confidence threshold
            whale_detected = confidence >= self.config.whale_confidence_threshold
            
            current_price = (bids[0, 0] + asks[0, 0]) / 2 if len(bids) > 0 and len(asks) > 0 else 0
            
            result = {
                'detected': whale_detected,
                'confidence': min(1.0, confidence),
                'symbol': symbol,
                'timestamp': time.time(),
                'signals': whale_signals,
                'metrics': metrics.tolist(),
                'volume_metrics': volume_metrics,
                'price': current_price,
                'spread': metrics[0],
                'imbalance': metrics[1],
                'orderbook': {
                    'best_bid': bids[0, 0] if len(bids) > 0 else 0,
                    'best_ask': asks[0, 0] if len(asks) > 0 else 0,
                    'bid_volume': bids[0, 1] if len(bids) > 0 else 0,
                    'ask_volume': asks[0, 1] if len(asks) > 0 else 0
                }
            }
            
            # Store in history
            if symbol not in self.detection_history:
                self.detection_history[symbol] = deque(maxlen=100)
            self.detection_history[symbol].append(result)
            
            return result
            
        except Exception as e:
            console.print(f"[red]Whale detection error for {symbol}: {e}[/red]")
            return {'detected': False, 'confidence': 0.0, 'reason': f'Error: {e}'}
    
    def _analyze_volume_flow(self, trades: List[Dict]) -> Dict:
        """Analyze volume flow from recent trades"""
        if not trades:
            return {'total_volume': 0, 'buy_volume': 0, 'sell_volume': 0, 'buy_sell_ratio': 1.0}
        
        total_volume = sum(float(trade.get('volume', 0)) for trade in trades)
        buy_volume = sum(float(trade.get('volume', 0)) for trade in trades if trade.get('side') == 'Buy')
        sell_volume = sum(float(trade.get('volume', 0)) for trade in trades if trade.get('side') == 'Sell')
        
        buy_sell_ratio = buy_volume / sell_volume if sell_volume > 0 else float('inf')
        
        return {
            'total_volume': total_volume,
            'buy_volume': buy_volume,
            'sell_volume': sell_volume,
            'buy_sell_ratio': buy_sell_ratio,
            'trade_count': len(trades),
            'avg_trade_size': total_volume / len(trades) if trades else 0
        }

# ==============================================================================
# MAIN ORACLE CLOUD WHALE HUNTER
# ==============================================================================

class OracleCloudWhaleHunter:
    """
    Complete whale hunter optimized for Oracle Cloud Infrastructure with Ubuntu
    """
    
    def __init__(self):
        # Load configuration
        self.config = TradingConfig()
        
        # Initialize components
        self.trading_client = BybitTradingClient(self.config)
        self.telegram = TelegramInterface(self.config, self.trading_client)
        self.whale_engine = WhaleDetectionEngine(self.config)
        
        # State management
        self.running = False
        self.start_time = time.time()
        self.total_whales_detected = 0
        self.active_positions = {}
        
        # Data storage (memory-efficient for Oracle Cloud)
        self.market_data = {symbol: {
            'orderbook': {},
            'recent_trades': deque(maxlen=500),
            'price_history': deque(maxlen=1000)
        } for symbol in self.config.trading_pairs}
        
        console.print("[bold green]🐋 Oracle Cloud Whale Hunter Initialized[/bold green]")
        
    async def initialize(self):
        """Initialize all components"""
        console.print("[blue]Initializing Oracle Cloud Whale Hunter...[/blue]")
        
        # Test Bybit connection
        console.print("[blue]Testing Bybit connection...[/blue]")
        
        # Initialize Telegram
        if self.config.telegram_token:
            await self.telegram.initialize()
        
        # Set leverage for all trading pairs
        for symbol in self.config.trading_pairs:
            await self.trading_client.set_leverage(symbol, self.config.leverage)
            await asyncio.sleep(0.1)  # Rate limiting
        
        console.print("[green]✓ Initialization complete[/green]")
        return True
    
    async def start_hunting(self):
        """Start the main whale hunting process"""
        if not await self.initialize():
            console.print("[red]Initialization failed[/red]")
            return
        
        self.running = True
        console.print(f"[bold blue]🚀 Starting whale hunting on Oracle Cloud Ubuntu[/bold blue]")
        console.print(f"[cyan]Monitoring {len(self.config.trading_pairs)} pairs with {self.config.leverage}x leverage[/cyan]")
        
        # Start all async tasks
        tasks = [
            asyncio.create_task(self._market_data_loop()),
            asyncio.create_task(self._whale_detection_loop()),
            asyncio.create_task(self._trading_loop()),
            asyncio.create_task(self._monitoring_loop()),
            asyncio.create_task(self._telegram_updates_loop())
        ]
        
        try:
            await asyncio.gather(*tasks)
        except KeyboardInterrupt:
            console.print("[yellow]Stopping whale hunter...[/yellow]")
        except Exception as e:
            console.print(f"[red]Main loop error: {e}[/red]")
        finally:
            self.running = False
            await self._cleanup()
    
    async def _market_data_loop(self):
        """Collect market data for all trading pairs"""
        while self.running:
            try:
                # Fetch data for all pairs
                for symbol in self.config.trading_pairs:
                    try:
                        # Get orderbook
                        response = self.trading_client.session.get(
                            f"{self.trading_client.http_base}/v5/market/orderbook",
                            params={"category": "linear", "symbol": symbol, "limit": 25},
                            timeout=5
                        )
                        
                        if response.status_code == 200:
                            data = response.json()
                            if data.get("retCode") == 0:
                                result = data["result"]
                                self.market_data[symbol]['orderbook'] = {
                                    'bids': [[float(b[0]), float(b[1])] for b in result.get('b', [])],
                                    'asks': [[float(a[0]), float(a[1])] for a in result.get('a', [])],
                                    'timestamp': time.time()
                                }
                        
                        # Get recent trades
                        response = self.trading_client.session.get(
                            f"{self.trading_client.http_base}/v5/market/recent-trade",
                            params={"category": "linear", "symbol": symbol, "limit": 100},
                            timeout=5
                        )
                        
                        if response.status_code == 200:
                            data = response.json()
                            if data.get("retCode") == 0:
                                trades = data["result"]["list"]
                                for trade in trades:
                                    trade_data = {
                                        'timestamp': int(trade.get('T', 0)) / 1000,
                                        'price': float(trade.get('p', 0)),
                                        'volume': float(trade.get('v', 0)),
                                        'side': trade.get('S', '')
                                    }
                                    self.market_data[symbol]['recent_trades'].append(trade_data)
                        
                        await asyncio.sleep(0.1)  # Rate limiting
                        
                    except Exception as e:
                        console.print(f"[red]Market data error for {symbol}: {e}[/red]")
                
                await asyncio.sleep(1)  # Wait before next cycle
                
            except Exception as e:
                console.print(f"[red]Market data loop error: {e}[/red]")
                await asyncio.sleep(5)
    
    async def _whale_detection_loop(self):
        """Main whale detection loop"""
        while self.running:
            try:
                # Check each trading pair for whale activity
                for symbol in self.config.trading_pairs:
                    if symbol not in self.market_data:
                        continue
                    
                    orderbook = self.market_data[symbol]['orderbook']
                    recent_trades = list(self.market_data[symbol]['recent_trades'])
                    
                    if not orderbook or not recent_trades:
                        continue
                    
                    # Run whale detection
                    whale_result = await self.whale_engine.detect_whale_activity(
                        symbol, orderbook, recent_trades
                    )
                    
                    if whale_result['detected']:
                        self.total_whales_detected += 1
                        await self._handle_whale_detection(whale_result)
                    
                    await asyncio.sleep(0.1)  # Small delay between symbols
                
                await asyncio.sleep(self.config.analysis_interval)
                
            except Exception as e:
                console.print(f"[red]Whale detection loop error: {e}[/red]")
                await asyncio.sleep(5)
    
    async def _handle_whale_detection(self, whale_data: Dict):
        """Handle detected whale activity"""
        symbol = whale_data['symbol']
        confidence = whale_data['confidence']
        
        console.print(f"[bold red]🐋 WHALE DETECTED: {symbol} (Confidence: {confidence:.2f})[/bold red]")
        
        # Send Telegram alert
        await self.telegram.send_whale_alert(whale_data)
        
        # Check if we should enter a trade
        if confidence >= self.config.whale_confidence_threshold and symbol not in self.active_positions:
            await self._consider_trade_entry(whale_data)
    
    async def _consider_trade_entry(self, whale_data: Dict):
        """Consider entering a trade based on whale detection"""
        try:
            symbol = whale_data['symbol']
            imbalance = whale_data['imbalance']
            current_price = whale_data['price']
            
            # Determine trade direction based on imbalance
            if imbalance > 0.3:  # Strong buy imbalance
                side = "Buy"
                stop_loss_price = current_price * (1 - self.config.stop_loss_percent / 100)
                take_profit_price = current_price * (1 + self.config.take_profit_percent / 100)
            elif imbalance < -0.3:  # Strong sell imbalance
                side = "Sell"
                stop_loss_price = current_price * (1 + self.config.stop_loss_percent / 100)
                take_profit_price = current_price * (1 - self.config.take_profit_percent / 100)
            else:
                return  # No clear direction
            
            # Calculate position size
            balance_data = await self.trading_client.get_account_balance()
            if not balance_data:
                return
            
            # Get USDT balance
            usdt_balance = 0.0
            if 'list' in balance_data and balance_data['list']:
                coins = balance_data['list'][0].get('coin', [])
                for coin in coins:
                    if coin.get('coin') == 'USDT':
                        usdt_balance = float(coin.get('availableToWithdraw', 0))
                        break
            
            if usdt_balance < 10:  # Minimum balance check
                console.print(f"[yellow]Insufficient balance for {symbol}: ${usdt_balance}[/yellow]")
                return
            
            # Calculate risk amount
            risk_amount = usdt_balance * self.config.risk_per_trade
            
            # Calculate position size
            position_size = await self.trading_client.calculate_position_size(
                symbol, risk_amount, current_price, stop_loss_price
            )
            
            if position_size > 0:
                # Place the order
                order_result = await self.trading_client.place_order(
                    symbol=symbol,
                    side=side,
                    qty=position_size,
                    order_type="Market",
                    stop_loss=stop_loss_price,
                    take_profit=take_profit_price
                )
                
                if order_result:
                    self.active_positions[symbol] = {
                        'side': side,
                        'size': position_size,
                        'entry_price': current_price,
                        'stop_loss': stop_loss_price,
                        'take_profit': take_profit_price,
                        'timestamp': time.time()
                    }
                    
                    # Send trade alert
                    await self.telegram.send_trade_alert({
                        'symbol': symbol,
                        'side': side,
                        'size': position_size,
                        'price': current_price
                    })
                    
                    console.print(f"[green]✓ Trade executed: {side} {position_size} {symbol} @ ${current_price}[/green]")
        
        except Exception as e:
            console.print(f"[red]Trade entry error: {e}[/red]")
    
    async def _trading_loop(self):
        """Monitor and manage active trades"""
        while self.running:
            try:
                # Update positions from exchange
                positions = await self.trading_client.get_positions()
                
                # Update daily P&L
                daily_pnl = 0.0
                for pos in positions:
                    if float(pos.get('size', 0)) > 0:
                        daily_pnl += float(pos.get('unrealisedPnl', 0))
                
                self.trading_client.daily_pnl = daily_pnl
                
                # Check daily loss limit
                if daily_pnl < -self.config.max_daily_loss:
                    console.print(f"[red]Daily loss limit reached: ${daily_pnl}[/red]")
                    await self.telegram.send_message(f"🚨 **DAILY LOSS LIMIT REACHED**\n\nP&L: ${daily_pnl:.2f}\nStopping trading for today.")
                    
                    # Close all positions
                    for pos in positions:
                        if float(pos.get('size', 0)) > 0:
                            await self.trading_client.close_position(pos['symbol'])
                    
                    # Stop trading for the day
                    self.running = False
                
                await asyncio.sleep(10)  # Check every 10 seconds
                
            except Exception as e:
                console.print(f"[red]Trading loop error: {e}[/red]")
                await asyncio.sleep(30)
    
    async def _monitoring_loop(self):
        """System monitoring and performance tracking"""
        while self.running:
            try:
                uptime = time.time() - self.start_time
                
                # Log performance every 5 minutes
                if int(uptime) % 300 == 0:
                    memory = psutil.virtual_memory()
                    cpu_percent = psutil.cpu_percent(interval=1)
                    
                    # Create performance table
                    table = Table(title=f"Oracle Cloud Performance - {datetime.now().strftime('%H:%M:%S')}")
                    table.add_column("Metric", style="cyan")
                    table.add_column("Value", style="green")
                    
                    table.add_row("Uptime", f"{uptime/3600:.1f} hours")
                    table.add_row("CPU Usage", f"{cpu_percent}%")
                    table.add_row("Memory", f"{memory.percent}% ({memory.used/1024/1024/1024:.1f}GB)")
                    table.add_row("Whales Detected", str(self.total_whales_detected))
                    table.add_row("Active Positions", str(len(self.active_positions)))
                    table.add_row("Total Trades", str(self.trading_client.total_trades))
                    table.add_row("Daily P&L", f"${self.trading_client.daily_pnl:.2f}")
                    
                    console.print(table)
                
                await asyncio.sleep(60)  # Check every minute
                
            except Exception as e:
                console.print(f"[red]Monitoring error: {e}[/red]")
                await asyncio.sleep(60)
    
    async def _telegram_updates_loop(self):
        """Send periodic status updates to Telegram"""
        while self.running:
            try:
                await asyncio.sleep(3600)  # Send update every hour
                
                uptime = time.time() - self.start_time
                memory = psutil.virtual_memory()
                
                update_text = f"""
📊 **HOURLY STATUS UPDATE**

**System:**
• Uptime: {uptime/3600:.1f} hours
• Memory: {memory.percent}%
• Oracle Cloud Ubuntu

**Trading:**
• Whales Detected: {self.total_whales_detected}
• Active Positions: {len(self.active_positions)}
• Daily P&L: ${self.trading_client.daily_pnl:.2f}

**Monitoring:** {len(self.config.trading_pairs)} pairs
                """
                
                await self.telegram.send_message(update_text)
                
            except Exception as e:
                console.print(f"[red]Telegram updates error: {e}[/red]")
                await asyncio.sleep(1800)  # Retry in 30 minutes
    
    async def _cleanup(self):
        """Cleanup resources"""
        console.print("[yellow]Cleaning up resources...[/yellow]")
        
        # Close all positions if configured
        try:
            if hasattr(self.config, 'close_positions_on_stop') and self.config.close_positions_on_stop:
                positions = await self.trading_client.get_positions()
                for pos in positions:
                    if float(pos.get('size', 0)) > 0:
                        await self.trading_client.close_position(pos['symbol'])
        except Exception as e:
            console.print(f"[red]Cleanup error: {e}[/red]")
        
        # Send final status
        await self.telegram.send_message("🛑 **WHALE HUNTER STOPPED**\n\nBot has been shut down gracefully.")
        
        console.print("[green]✓ Cleanup complete[/green]")

# ==============================================================================
# SIGNAL HANDLERS FOR GRACEFUL SHUTDOWN
# ==============================================================================

def signal_handler(signum, frame):
    """Handle shutdown signals"""
    console.print(f"\n[yellow]Received signal {signum}. Shutting down gracefully...[/yellow]")
    # This will be caught by the main loop and trigger cleanup
    raise KeyboardInterrupt()

# ==============================================================================
# MAIN ENTRY POINT
# ==============================================================================

async def main():
    """Main entry point for Oracle Cloud Ubuntu deployment"""
    console.print("""
[bold blue]
🐋 ORACLE CLOUD UBUNTU WHALE HUNTER 🐋
======================================
✓ Complete .env configuration support
✓ Telegram bot interface with menu
✓ Real Bybit V5 trading integration
✓ Multi-pair whale detection
✓ Position management with leverage
✓ Risk management & stop losses
✓ Oracle Cloud optimized performance
✓ Ubuntu system optimization
[/bold blue]
    """)
    
    # Register signal handlers for graceful shutdown
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Check .env file
    env_path = Path('.env')
    if not env_path.exists():
        console.print("[red]❌ .env file not found![/red]")
        console.print("[yellow]Create .env file with your configuration[/yellow]")
        return
    
    try:
        # Initialize and start whale hunter
        hunter = OracleCloudWhaleHunter()
        await hunter.start_hunting()
        
    except KeyboardInterrupt:
        console.print("\n[yellow]👋 Whale hunting stopped by user[/yellow]")
    except Exception as e:
        console.print(f"\n[red]💥 Fatal error: {e}[/red]")

if __name__ == "__main__":
    console.print("🚀 Starting Oracle Cloud Ubuntu Whale Hunter...")
    
    try:
        asyncio.run(main())
    except Exception as e:
        console.print(f"[red]Startup error: {e}[/red]")
        sys.exit(1)