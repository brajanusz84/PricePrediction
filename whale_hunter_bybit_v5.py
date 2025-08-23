"""
WHALE HUNTER - Real Bybit V5 API Integration
===========================================
Uses REAL Bybit V5 API for:
- Live market data
- Real orderbook depth
- Actual trade execution
- WebSocket feeds
- Position management

Requirements: pip install pybit requests websockets
"""

import asyncio
import time
import numpy as np
import polars as pl
import orjson
from numba import njit, prange
import websockets
import hmac
import hashlib
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
import logging
from rich.console import Console
from rich.table import Table
import requests
import uvloop

# Install uvloop for better performance
uvloop.install()

console = Console()

# ==============================================================================
# REAL BYBIT V5 API CLIENT
# ==============================================================================

class BybitV5Client:
    """
    Real Bybit V5 API Client with WebSocket support
    """
    
    def __init__(self, api_key: str = "", api_secret: str = "", testnet: bool = True):
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        
        # API endpoints
        if testnet:
            self.http_base = "https://api-testnet.bybit.com"
            self.ws_public = "wss://stream-testnet.bybit.com/v5/public/linear"
            self.ws_private = "wss://stream-testnet.bybit.com/v5/private"
        else:
            self.http_base = "https://api.bybit.com"
            self.ws_public = "wss://stream.bybit.com/v5/public/linear"
            self.ws_private = "wss://stream.bybit.com/v5/private"
        
        self.session = requests.Session()
        self.recv_window = 5000
        
        console.print(f"[green]✓ Bybit V5 Client initialized ({'Testnet' if testnet else 'Mainnet'})[/green]")
    
    def _generate_signature(self, params: str, timestamp: str) -> str:
        """Generate signature for authenticated requests"""
        param_str = timestamp + self.api_key + self.recv_window + params
        return hmac.new(
            self.api_secret.encode('utf-8'),
            param_str.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
    
    def _get_headers(self, params: str = "") -> Dict[str, str]:
        """Get headers for API requests"""
        timestamp = str(int(time.time() * 1000))
        
        headers = {
            "X-BAPI-API-KEY": self.api_key,
            "X-BAPI-TIMESTAMP": timestamp,
            "X-BAPI-RECV-WINDOW": str(self.recv_window),
            "Content-Type": "application/json"
        }
        
        if self.api_key and self.api_secret:
            signature = self._generate_signature(params, timestamp)
            headers["X-BAPI-SIGN"] = signature
        
        return headers
    
    async def get_server_time(self) -> Dict:
        """Get server time to check connection"""
        try:
            response = self.session.get(f"{self.http_base}/v5/market/time")
            if response.status_code == 200:
                return response.json()
        except Exception as e:
            console.print(f"[red]Server time error: {e}[/red]")
        return {}
    
    async def get_orderbook(self, symbol: str = "BTCUSDT", limit: int = 25) -> Dict:
        """Get real orderbook data"""
        try:
            params = {
                "category": "linear",
                "symbol": symbol,
                "limit": limit
            }
            
            response = self.session.get(
                f"{self.http_base}/v5/market/orderbook",
                params=params
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("retCode") == 0:
                    return data["result"]
                else:
                    console.print(f"[red]API Error: {data.get('retMsg')}[/red]")
            
        except Exception as e:
            console.print(f"[red]Orderbook error: {e}[/red]")
        
        return {}
    
    async def get_ticker(self, symbol: str = "BTCUSDT") -> Dict:
        """Get real ticker data"""
        try:
            params = {
                "category": "linear", 
                "symbol": symbol
            }
            
            response = self.session.get(
                f"{self.http_base}/v5/market/tickers",
                params=params
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("retCode") == 0 and data.get("result", {}).get("list"):
                    return data["result"]["list"][0]
                    
        except Exception as e:
            console.print(f"[red]Ticker error: {e}[/red]")
        
        return {}
    
    async def get_klines(self, symbol: str = "BTCUSDT", interval: str = "1", limit: int = 200) -> List:
        """Get real kline/candlestick data"""
        try:
            params = {
                "category": "linear",
                "symbol": symbol,
                "interval": interval,
                "limit": limit
            }
            
            response = self.session.get(
                f"{self.http_base}/v5/market/kline",
                params=params
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("retCode") == 0:
                    return data["result"]["list"]
                    
        except Exception as e:
            console.print(f"[red]Klines error: {e}[/red]")
        
        return []
    
    async def get_recent_trades(self, symbol: str = "BTCUSDT", limit: int = 100) -> List:
        """Get recent trades for volume analysis"""
        try:
            params = {
                "category": "linear",
                "symbol": symbol,
                "limit": limit
            }
            
            response = self.session.get(
                f"{self.http_base}/v5/market/recent-trade",
                params=params
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("retCode") == 0:
                    return data["result"]["list"]
                    
        except Exception as e:
            console.print(f"[red]Recent trades error: {e}[/red]")
        
        return []
    
    async def get_account_balance(self) -> Dict:
        """Get account balance (requires API keys)"""
        if not self.api_key or not self.api_secret:
            return {}
        
        try:
            params = '{"accountType":"UNIFIED"}'
            headers = self._get_headers(params)
            
            response = self.session.get(
                f"{self.http_base}/v5/account/wallet-balance?accountType=UNIFIED",
                headers=headers
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("retCode") == 0:
                    return data["result"]
                    
        except Exception as e:
            console.print(f"[red]Balance error: {e}[/red]")
        
        return {}
    
    async def place_order(self, symbol: str, side: str, order_type: str, qty: str, 
                         price: str = None, time_in_force: str = "GTC") -> Dict:
        """Place real order (requires API keys)"""
        if not self.api_key or not self.api_secret:
            console.print("[yellow]API keys required for trading[/yellow]")
            return {}
        
        try:
            order_data = {
                "category": "linear",
                "symbol": symbol,
                "side": side,
                "orderType": order_type,
                "qty": qty,
                "timeInForce": time_in_force
            }
            
            if price and order_type == "Limit":
                order_data["price"] = price
            
            params = orjson.dumps(order_data).decode()
            headers = self._get_headers(params)
            
            response = self.session.post(
                f"{self.http_base}/v5/order/create",
                headers=headers,
                data=params
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("retCode") == 0:
                    console.print(f"[green]✓ Order placed: {data['result']}[/green]")
                    return data["result"]
                else:
                    console.print(f"[red]Order failed: {data.get('retMsg')}[/red]")
                    
        except Exception as e:
            console.print(f"[red]Order error: {e}[/red]")
        
        return {}

# ==============================================================================
# BYBIT V5 WEBSOCKET CLIENT
# ==============================================================================

class BybitV5WebSocket:
    """
    Real-time WebSocket client for Bybit V5
    """
    
    def __init__(self, client: BybitV5Client):
        self.client = client
        self.websocket = None
        self.subscriptions = []
        self.running = False
        
    async def connect(self):
        """Connect to Bybit V5 WebSocket"""
        try:
            self.websocket = await websockets.connect(
                self.client.ws_public,
                ping_interval=20,
                ping_timeout=10,
                close_timeout=10
            )
            self.running = True
            console.print("[green]✓ WebSocket connected[/green]")
            return True
        except Exception as e:
            console.print(f"[red]WebSocket connection failed: {e}[/red]")
            return False
    
    async def subscribe(self, topics: List[str]):
        """Subscribe to WebSocket topics"""
        if not self.websocket:
            return False
        
        try:
            subscription = {
                "op": "subscribe",
                "args": topics
            }
            
            await self.websocket.send(orjson.dumps(subscription).decode())
            self.subscriptions.extend(topics)
            console.print(f"[green]✓ Subscribed to: {topics}[/green]")
            return True
            
        except Exception as e:
            console.print(f"[red]Subscription failed: {e}[/red]")
            return False
    
    async def listen(self, callback):
        """Listen to WebSocket messages"""
        if not self.websocket:
            return
        
        try:
            while self.running:
                message = await self.websocket.recv()
                data = orjson.loads(message)
                
                # Handle subscription confirmations
                if data.get("success") and data.get("op") == "subscribe":
                    continue
                
                # Handle data messages
                if "topic" in data and "data" in data:
                    await callback(data)
                    
        except websockets.exceptions.ConnectionClosed:
            console.print("[yellow]WebSocket disconnected[/yellow]")
            self.running = False
        except Exception as e:
            console.print(f"[red]WebSocket error: {e}[/red]")
    
    async def close(self):
        """Close WebSocket connection"""
        self.running = False
        if self.websocket:
            await self.websocket.close()

# ==============================================================================
# REAL DATA PROCESSOR
# ==============================================================================

class RealBybitDataProcessor:
    """
    Process real Bybit V5 data for whale detection
    """
    
    def __init__(self, client: BybitV5Client):
        self.client = client
        self.websocket = BybitV5WebSocket(client)
        
        # Real data storage using Polars for performance
        self.price_data = pl.DataFrame(schema={
            'timestamp': pl.Float64,
            'price': pl.Float64,
            'volume': pl.Float64,
            'turnover': pl.Float64
        })
        
        self.orderbook_data = {}
        self.recent_trades = []
        self.last_update = 0
        
    async def start_real_data_feed(self, symbol: str = "BTCUSDT"):
        """Start real-time data feed"""
        console.print(f"[blue]Starting real data feed for {symbol}[/blue]")
        
        # Connect WebSocket
        if not await self.websocket.connect():
            return False
        
        # Subscribe to real-time data
        topics = [
            f"orderbook.25.{symbol}",    # Orderbook depth
            f"publicTrade.{symbol}",     # Recent trades
            f"tickers.{symbol}"          # Ticker updates
        ]
        
        if not await self.websocket.subscribe(topics):
            return False
        
        # Start listening
        await self.websocket.listen(self._process_websocket_data)
    
    async def _process_websocket_data(self, data: Dict):
        """Process incoming WebSocket data"""
        topic = data.get("topic", "")
        ws_data = data.get("data", {})
        
        try:
            if "orderbook" in topic:
                await self._process_orderbook(ws_data)
            elif "publicTrade" in topic:
                await self._process_trades(ws_data)
            elif "tickers" in topic:
                await self._process_ticker(ws_data)
                
        except Exception as e:
            console.print(f"[red]Data processing error: {e}[/red]")
    
    async def _process_orderbook(self, data: Dict):
        """Process real orderbook updates"""
        if isinstance(data, dict):
            bids = data.get("b", [])
            asks = data.get("a", [])
            
            if bids and asks:
                self.orderbook_data = {
                    'bids': [[float(b[0]), float(b[1])] for b in bids],
                    'asks': [[float(a[0]), float(a[1])] for a in asks],
                    'timestamp': time.time()
                }
    
    async def _process_trades(self, data: List):
        """Process real trade updates"""
        if isinstance(data, list):
            for trade in data:
                trade_data = {
                    'timestamp': int(trade.get('T', 0)) / 1000,
                    'price': float(trade.get('p', 0)),
                    'volume': float(trade.get('v', 0)),
                    'side': trade.get('S', '')
                }
                self.recent_trades.append(trade_data)
                
                # Keep only recent trades (last 1000)
                if len(self.recent_trades) > 1000:
                    self.recent_trades = self.recent_trades[-1000:]
    
    async def _process_ticker(self, data: Dict):
        """Process ticker updates"""
        if isinstance(data, dict):
            price = float(data.get('lastPrice', 0))
            volume24h = float(data.get('volume24h', 0))
            turnover24h = float(data.get('turnover24h', 0))
            
            if price > 0:
                # Add to Polars DataFrame
                new_row = pl.DataFrame({
                    'timestamp': [time.time()],
                    'price': [price],
                    'volume': [volume24h],
                    'turnover': [turnover24h]
                })
                
                self.price_data = pl.concat([self.price_data, new_row]).tail(1000)
                self.last_update = time.time()
    
    def get_current_orderbook(self) -> Dict:
        """Get current orderbook data"""
        return self.orderbook_data
    
    def get_recent_price_data(self) -> pl.DataFrame:
        """Get recent price data as Polars DataFrame"""
        return self.price_data
    
    def get_trade_volume_analysis(self, minutes: int = 5) -> Dict:
        """Analyze recent trade volume"""
        if not self.recent_trades:
            return {}
        
        cutoff_time = time.time() - (minutes * 60)
        recent = [t for t in self.recent_trades if t['timestamp'] > cutoff_time]
        
        if not recent:
            return {}
        
        # Calculate volume metrics
        total_volume = sum(t['volume'] for t in recent)
        buy_volume = sum(t['volume'] for t in recent if t['side'] == 'Buy')
        sell_volume = sum(t['volume'] for t in recent if t['side'] == 'Sell')
        
        return {
            'total_volume': total_volume,
            'buy_volume': buy_volume,
            'sell_volume': sell_volume,
            'buy_sell_ratio': buy_volume / sell_volume if sell_volume > 0 else 0,
            'trade_count': len(recent),
            'avg_trade_size': total_volume / len(recent) if recent else 0
        }

# ==============================================================================
# ENHANCED WHALE DETECTOR WITH REAL DATA
# ==============================================================================

class RealDataWhaleDetector:
    """
    Whale detector using real Bybit V5 data
    """
    
    def __init__(self, data_processor: RealBybitDataProcessor):
        self.data_processor = data_processor
        self.detection_history = []
    
    @njit(cache=True, fastmath=True, parallel=True)
    def _fast_orderbook_analysis(self, bids: np.ndarray, asks: np.ndarray) -> np.ndarray:
        """Ultra-fast orderbook analysis with real data"""
        if len(bids) == 0 or len(asks) == 0:
            return np.zeros(8)
        
        results = np.zeros(8)
        
        for i in prange(8):
            if i == 0:  # Spread
                results[i] = (asks[0, 0] - bids[0, 0]) / bids[0, 0]
                
            elif i == 1:  # Bid-Ask Imbalance
                bid_vol = bids[0, 1] if len(bids) > 0 else 0
                ask_vol = asks[0, 1] if len(asks) > 0 else 0
                total_vol = bid_vol + ask_vol
                if total_vol > 0:
                    results[i] = (bid_vol - ask_vol) / total_vol
                    
            elif i == 2:  # Depth Ratio (top 5 vs total)
                if len(bids) >= 10 and len(asks) >= 10:
                    top5_bid = np.sum(bids[:5, 1])
                    total_bid = np.sum(bids[:10, 1])
                    if total_bid > 0:
                        results[i] = top5_bid / total_bid
                        
            elif i == 3:  # Large Order Detection
                if len(bids) >= 5:
                    avg_bid_size = np.mean(bids[:5, 1])
                    max_bid_size = np.max(bids[:5, 1])
                    if avg_bid_size > 0:
                        results[i] = max_bid_size / avg_bid_size
                        
            elif i == 4:  # Price Level Concentration
                if len(bids) >= 10:
                    price_range = bids[0, 0] - bids[9, 0]
                    top3_range = bids[0, 0] - bids[2, 0]
                    if price_range > 0:
                        results[i] = top3_range / price_range
                        
            elif i == 5:  # Volume Weighted Price
                if len(bids) >= 5:
                    total_vol = np.sum(bids[:5, 1])
                    if total_vol > 0:
                        vwap = np.sum(bids[:5, 0] * bids[:5, 1]) / total_vol
                        results[i] = vwap / bids[0, 0]
                        
            elif i == 6:  # Liquidity Gradient
                if len(bids) >= 5:
                    vol_gradient = 0.0
                    for j in range(4):
                        vol_gradient += abs(bids[j, 1] - bids[j+1, 1])
                    results[i] = vol_gradient / np.sum(bids[:5, 1])
                    
            elif i == 7:  # Market Depth Score
                if len(bids) >= 10 and len(asks) >= 10:
                    total_liquidity = np.sum(bids[:10, 1]) + np.sum(asks[:10, 1])
                    price_range = asks[9, 0] - bids[9, 0]
                    if price_range > 0:
                        results[i] = total_liquidity / price_range
        
        return results
    
    async def detect_whale_activity(self) -> Dict:
        """Detect whale activity using real market data"""
        current_time = time.time()
        
        # Get real orderbook
        orderbook = self.data_processor.get_current_orderbook()
        if not orderbook:
            return {'detected': False, 'confidence': 0.0, 'reason': 'No orderbook data'}
        
        # Get volume analysis
        volume_analysis = self.data_processor.get_trade_volume_analysis()
        if not volume_analysis:
            return {'detected': False, 'confidence': 0.0, 'reason': 'No volume data'}
        
        # Prepare orderbook for analysis
        bids = np.array(orderbook['bids'][:25], dtype=np.float64)
        asks = np.array(orderbook['asks'][:25], dtype=np.float64)
        
        # Fast orderbook analysis
        orderbook_metrics = self._fast_orderbook_analysis(bids, asks)
        
        # Calculate whale probability
        whale_signals = []
        confidence = 0.0
        
        # 1. Large imbalance detection
        imbalance = abs(orderbook_metrics[1])
        if imbalance > 0.3:
            whale_signals.append(f"Large imbalance: {imbalance:.3f}")
            confidence += 0.25
        
        # 2. Unusual volume ratio
        buy_sell_ratio = volume_analysis.get('buy_sell_ratio', 1.0)
        if buy_sell_ratio > 2.0 or buy_sell_ratio < 0.5:
            whale_signals.append(f"Volume ratio: {buy_sell_ratio:.2f}")
            confidence += 0.20
        
        # 3. Large order detection
        large_order_ratio = orderbook_metrics[3]
        if large_order_ratio > 3.0:
            whale_signals.append(f"Large order: {large_order_ratio:.2f}x avg")
            confidence += 0.20
        
        # 4. Tight spread with high volume
        spread = orderbook_metrics[0]
        total_volume = volume_analysis.get('total_volume', 0)
        if spread < 0.0005 and total_volume > 1000:  # Tight spread + high volume
            whale_signals.append(f"Tight spread + volume: {spread:.5f}")
            confidence += 0.15
        
        # 5. Price level concentration
        concentration = orderbook_metrics[4]
        if concentration > 0.8:  # High concentration in top levels
            whale_signals.append(f"Price concentration: {concentration:.3f}")
            confidence += 0.15
        
        # 6. Market depth anomaly
        depth_score = orderbook_metrics[7]
        if depth_score > 100000:  # Very high liquidity
            whale_signals.append(f"High depth: {depth_score:.0f}")
            confidence += 0.10
        
        # Determine detection
        whale_detected = confidence > 0.6
        
        result = {
            'detected': whale_detected,
            'confidence': min(1.0, confidence),
            'timestamp': current_time,
            'signals': whale_signals,
            'orderbook_metrics': orderbook_metrics.tolist(),
            'volume_analysis': volume_analysis,
            'market_data': {
                'best_bid': bids[0, 0] if len(bids) > 0 else 0,
                'best_ask': asks[0, 0] if len(asks) > 0 else 0,
                'spread': spread,
                'mid_price': (bids[0, 0] + asks[0, 0]) / 2 if len(bids) > 0 and len(asks) > 0 else 0
            }
        }
        
        # Store in history
        self.detection_history.append(result)
        if len(self.detection_history) > 100:
            self.detection_history = self.detection_history[-100:]
        
        return result

# ==============================================================================
# MAIN REAL BYBIT WHALE HUNTER
# ==============================================================================

class RealBybitWhaleHunter:
    """
    Complete whale hunter using real Bybit V5 API
    """
    
    def __init__(self, api_key: str = "", api_secret: str = "", testnet: bool = True):
        self.client = BybitV5Client(api_key, api_secret, testnet)
        self.data_processor = RealBybitDataProcessor(self.client)
        self.whale_detector = RealDataWhaleDetector(self.data_processor)
        
        self.running = False
        self.detection_count = 0
        self.start_time = time.time()
        
        console.print("[bold green]🐋 Real Bybit V5 Whale Hunter Initialized[/bold green]")
    
    async def test_connection(self) -> bool:
        """Test connection to Bybit API"""
        console.print("[blue]Testing Bybit V5 connection...[/blue]")
        
        # Test server time
        server_time = await self.client.get_server_time()
        if server_time:
            console.print(f"[green]✓ Server time: {server_time}[/green]")
        else:
            console.print("[red]✗ Server connection failed[/red]")
            return False
        
        # Test market data
        ticker = await self.client.get_ticker("BTCUSDT")
        if ticker:
            price = ticker.get('lastPrice', 'N/A')
            console.print(f"[green]✓ BTC Price: ${price}[/green]")
        else:
            console.print("[red]✗ Market data failed[/red]")
            return False
        
        # Test orderbook
        orderbook = await self.client.get_orderbook("BTCUSDT", 5)
        if orderbook:
            console.print(f"[green]✓ Orderbook: {len(orderbook.get('b', []))} bids, {len(orderbook.get('a', []))} asks[/green]")
        else:
            console.print("[red]✗ Orderbook failed[/red]")
            return False
        
        return True
    
    async def start_hunting(self, symbol: str = "BTCUSDT"):
        """Start whale hunting with real data"""
        if not await self.test_connection():
            console.print("[red]Connection test failed. Aborting.[/red]")
            return
        
        self.running = True
        console.print(f"[bold blue]🚀 Starting whale hunting for {symbol}[/bold blue]")
        
        # Start real-time data feed
        data_task = asyncio.create_task(
            self.data_processor.start_real_data_feed(symbol)
        )
        
        # Start detection loop
        detection_task = asyncio.create_task(
            self._detection_loop()
        )
        
        # Start monitoring
        monitor_task = asyncio.create_task(
            self._monitoring_loop()
        )
        
        try:
            await asyncio.gather(data_task, detection_task, monitor_task)
        except KeyboardInterrupt:
            console.print("[yellow]Stopping whale hunter...[/yellow]")
        finally:
            self.running = False
            await self.data_processor.websocket.close()
    
    async def _detection_loop(self):
        """Main whale detection loop"""
        while self.running:
            try:
                # Wait for data to be available
                if time.time() - self.data_processor.last_update < 60:  # Data is recent
                    
                    # Run whale detection
                    result = await self.whale_detector.detect_whale_activity()
                    self.detection_count += 1
                    
                    # Display results
                    if result['detected']:
                        console.print(f"[bold red]🐋 WHALE DETECTED! Confidence: {result['confidence']:.2f}[/bold red]")
                        
                        # Display signals
                        table = Table(title="Whale Signals")
                        table.add_column("Signal", style="cyan")
                        for signal in result['signals']:
                            table.add_row(signal)
                        console.print(table)
                        
                        # Display market data
                        market = result['market_data']
                        console.print(f"Price: ${market['mid_price']:.2f}, Spread: {market['spread']*100:.3f}%")
                    
                    elif self.detection_count % 20 == 0:  # Log every 20 cycles
                        console.print(f"Scanning... Confidence: {result['confidence']:.2f}")
                
                await asyncio.sleep(2)  # Check every 2 seconds
                
            except Exception as e:
                console.print(f"[red]Detection error: {e}[/red]")
                await asyncio.sleep(5)
    
    async def _monitoring_loop(self):
        """System monitoring loop"""
        while self.running:
            try:
                uptime = time.time() - self.start_time
                
                # Log stats every 5 minutes
                if self.detection_count > 0 and self.detection_count % 150 == 0:
                    
                    table = Table(title="Whale Hunter Stats")
                    table.add_column("Metric", style="cyan")
                    table.add_column("Value", style="green")
                    
                    table.add_row("Uptime", f"{uptime/60:.1f} minutes")
                    table.add_row("Detections Run", str(self.detection_count))
                    table.add_row("Detection Rate", f"{self.detection_count/uptime:.2f}/sec")
                    table.add_row("Data Points", str(len(self.data_processor.price_data)))
                    table.add_row("Recent Trades", str(len(self.data_processor.recent_trades)))
                    
                    console.print(table)
                
                await asyncio.sleep(10)
                
            except Exception as e:
                console.print(f"[red]Monitoring error: {e}[/red]")
                await asyncio.sleep(30)

# ==============================================================================
# USAGE EXAMPLE
# ==============================================================================

async def main():
    """Main entry point"""
    console.print("""
[bold blue]
🐋 BYBIT V5 WHALE HUNTER - REAL DATA EDITION 🐋
===============================================
✓ Real Bybit V5 API integration
✓ Live WebSocket data feeds  
✓ Actual orderbook analysis
✓ Real trade volume detection
✓ Live market data processing
[/bold blue]
    """)
    
    # Initialize with your API keys (optional for market data)
    # For trading, you'll need real API keys
    hunter = RealBybitWhaleHunter(
        api_key="",        # Add your API key here
        api_secret="",     # Add your secret here  
        testnet=True       # Use testnet for safety
    )
    
    try:
        await hunter.start_hunting("BTCUSDT")
    except Exception as e:
        console.print(f"[bold red]Error: {e}[/bold red]")

if __name__ == "__main__":
    console.print("🚀 Starting Real Bybit V5 Whale Hunter...")
    
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]👋 Whale hunting stopped by user[/yellow]")
    except Exception as e:
        console.print(f"\n[red]💥 Startup error: {e}[/red]")
        console.print("[blue]💡 Install requirements: pip install pybit requests websockets rich polars orjson numba[/blue]")