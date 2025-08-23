"""
WHALE HUNTER - Cloud Optimized (No Redis)
=========================================
Optimized for cloud deployment without external dependencies:
- No Redis requirement
- In-memory caching with LRU
- Simplified architecture
- Ready for cloud deployment
- All performance optimizations maintained

Requirements: pip install pybit websockets polars orjson numba uvloop rich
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
from dataclasses import dataclass, field
import logging
from rich.console import Console
from rich.table import Table
from rich.live import Live
from rich.panel import Panel
import requests
import uvloop
from collections import deque, OrderedDict
import threading
import weakref
import gc

# Install uvloop for better performance
uvloop.install()

console = Console()

# ==============================================================================
# IN-MEMORY CACHE (Redis Replacement)
# ==============================================================================

class LRUCache:
    """
    Thread-safe LRU cache to replace Redis
    Simple, fast, no external dependencies
    """
    
    def __init__(self, max_size: int = 1000, ttl_seconds: int = 300):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self.cache = OrderedDict()
        self.timestamps = {}
        self.lock = threading.RLock()
    
    def get(self, key: str) -> Optional[Dict]:
        """Get item from cache"""
        with self.lock:
            if key not in self.cache:
                return None
            
            # Check TTL
            if time.time() - self.timestamps[key] > self.ttl_seconds:
                del self.cache[key]
                del self.timestamps[key]
                return None
            
            # Move to end (mark as recently used)
            self.cache.move_to_end(key)
            return self.cache[key]
    
    def set(self, key: str, value: Dict, ttl: Optional[int] = None):
        """Set item in cache"""
        with self.lock:
            # Remove oldest items if cache is full
            while len(self.cache) >= self.max_size:
                oldest_key = next(iter(self.cache))
                del self.cache[oldest_key]
                del self.timestamps[oldest_key]
            
            self.cache[key] = value
            self.timestamps[key] = time.time()
            
            # Move to end
            self.cache.move_to_end(key)
    
    def clear(self):
        """Clear all cached items"""
        with self.lock:
            self.cache.clear()
            self.timestamps.clear()
    
    def size(self) -> int:
        """Get current cache size"""
        with self.lock:
            return len(self.cache)
    
    def cleanup_expired(self):
        """Remove expired items"""
        with self.lock:
            current_time = time.time()
            expired_keys = [
                key for key, timestamp in self.timestamps.items()
                if current_time - timestamp > self.ttl_seconds
            ]
            
            for key in expired_keys:
                del self.cache[key]
                del self.timestamps[key]

class InMemoryDataStore:
    """
    High-performance in-memory data store
    Replaces Redis with thread-safe operations
    """
    
    def __init__(self):
        self.signal_cache = LRUCache(max_size=500, ttl_seconds=300)  # 5 min TTL
        self.market_cache = LRUCache(max_size=1000, ttl_seconds=60)  # 1 min TTL
        self.stats_cache = LRUCache(max_size=100, ttl_seconds=900)   # 15 min TTL
        
        # Performance counters
        self.hits = 0
        self.misses = 0
        self.lock = threading.RLock()
    
    async def cache_signal(self, signal_id: str, data: Dict, ttl: int = 300):
        """Cache signal data"""
        try:
            # Use msgpack-like compression (orjson is already fast)
            compressed_data = orjson.dumps(data)
            self.signal_cache.set(signal_id, {
                'data': compressed_data,
                'timestamp': time.time()
            })
        except Exception as e:
            console.print(f"[yellow]Cache write error: {e}[/yellow]")
    
    async def get_cached_signal(self, signal_id: str) -> Optional[Dict]:
        """Get cached signal data"""
        try:
            cached = self.signal_cache.get(signal_id)
            if cached:
                with self.lock:
                    self.hits += 1
                return orjson.loads(cached['data'])
            else:
                with self.lock:
                    self.misses += 1
                return None
        except Exception as e:
            console.print(f"[yellow]Cache read error: {e}[/yellow]")
            return None
    
    async def cache_market_data(self, symbol: str, data: Dict):
        """Cache market data"""
        self.market_cache.set(f"market:{symbol}", data)
    
    async def get_market_data(self, symbol: str) -> Optional[Dict]:
        """Get cached market data"""
        return self.market_cache.get(f"market:{symbol}")
    
    def get_cache_stats(self) -> Dict:
        """Get cache performance statistics"""
        with self.lock:
            total_requests = self.hits + self.misses
            hit_rate = (self.hits / total_requests * 100) if total_requests > 0 else 0
            
            return {
                'hits': self.hits,
                'misses': self.misses,
                'hit_rate': hit_rate,
                'signal_cache_size': self.signal_cache.size(),
                'market_cache_size': self.market_cache.size(),
                'stats_cache_size': self.stats_cache.size()
            }
    
    def cleanup(self):
        """Cleanup expired items from all caches"""
        self.signal_cache.cleanup_expired()
        self.market_cache.cleanup_expired()
        self.stats_cache.cleanup_expired()
        
        # Force garbage collection
        gc.collect()

# ==============================================================================
# CLOUD-OPTIMIZED CONFIGURATION
# ==============================================================================

@dataclass
class CloudConfig:
    """Configuration optimized for cloud deployment"""
    # API settings
    api_key: str = ""
    api_secret: str = ""
    testnet: bool = True
    
    # Performance settings (cloud-optimized)
    max_memory_mb: int = 512        # Conservative for cloud
    cache_size: int = 1000          # Reasonable cache size
    cleanup_interval: int = 300     # 5 minutes
    
    # Network settings
    http_timeout: float = 10.0
    websocket_timeout: float = 30.0
    max_reconnect_attempts: int = 10
    reconnect_delay: float = 5.0
    
    # Data processing
    max_price_history: int = 1000   # Keep reasonable amount
    max_trade_history: int = 500    # Don't store too much
    analysis_interval: float = 2.0  # 2 seconds
    
    # Monitoring
    log_level: str = "INFO"
    performance_log_interval: int = 300  # 5 minutes
    
    def __post_init__(self):
        """Validate cloud configuration"""
        if self.max_memory_mb < 256:
            raise ValueError("Minimum 256MB memory required")

# ==============================================================================
# BYBIT V5 CLIENT (SIMPLIFIED)
# ==============================================================================

class CloudBybitV5Client:
    """
    Simplified Bybit V5 client optimized for cloud deployment
    """
    
    def __init__(self, config: CloudConfig):
        self.config = config
        self.session = requests.Session()
        
        # Set API endpoints
        if config.testnet:
            self.http_base = "https://api-testnet.bybit.com"
            self.ws_public = "wss://stream-testnet.bybit.com/v5/public/linear"
        else:
            self.http_base = "https://api.bybit.com"
            self.ws_public = "wss://stream.bybit.com/v5/public/linear"
        
        # Connection settings
        self.session.timeout = config.http_timeout
        
        console.print(f"[green]✓ Cloud Bybit V5 Client ({'Testnet' if config.testnet else 'Mainnet'})[/green]")
    
    def _generate_signature(self, params: str, timestamp: str) -> str:
        """Generate API signature"""
        if not self.config.api_key or not self.config.api_secret:
            return ""
        
        param_str = timestamp + self.config.api_key + "5000" + params
        return hmac.new(
            self.config.api_secret.encode('utf-8'),
            param_str.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
    
    async def get_orderbook(self, symbol: str = "BTCUSDT") -> Dict:
        """Get orderbook with error handling"""
        try:
            response = self.session.get(
                f"{self.http_base}/v5/market/orderbook",
                params={"category": "linear", "symbol": symbol, "limit": 25},
                timeout=self.config.http_timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("retCode") == 0:
                    return data["result"]
            
        except Exception as e:
            console.print(f"[red]Orderbook error: {e}[/red]")
        
        return {}
    
    async def get_ticker(self, symbol: str = "BTCUSDT") -> Dict:
        """Get ticker data"""
        try:
            response = self.session.get(
                f"{self.http_base}/v5/market/tickers",
                params={"category": "linear", "symbol": symbol},
                timeout=self.config.http_timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("retCode") == 0 and data.get("result", {}).get("list"):
                    return data["result"]["list"][0]
        
        except Exception as e:
            console.print(f"[red]Ticker error: {e}[/red]")
        
        return {}

# ==============================================================================
# CLOUD WEBSOCKET CLIENT
# ==============================================================================

class CloudWebSocket:
    """
    Robust WebSocket client for cloud deployment
    """
    
    def __init__(self, client: CloudBybitV5Client):
        self.client = client
        self.websocket = None
        self.running = False
        self.reconnect_count = 0
        self.last_ping = time.time()
    
    async def connect_with_retry(self) -> bool:
        """Connect with automatic retry logic"""
        for attempt in range(self.client.config.max_reconnect_attempts):
            try:
                console.print(f"[blue]WebSocket connection attempt {attempt + 1}[/blue]")
                
                self.websocket = await websockets.connect(
                    self.client.config.ws_public,
                    ping_interval=20,
                    ping_timeout=10,
                    close_timeout=5,
                    max_size=2**20,  # 1MB max message size
                    compression=None  # Disable compression for speed
                )
                
                self.running = True
                self.reconnect_count = attempt
                console.print("[green]✓ WebSocket connected[/green]")
                return True
                
            except Exception as e:
                console.print(f"[yellow]Connection attempt {attempt + 1} failed: {e}[/yellow]")
                if attempt < self.client.config.max_reconnect_attempts - 1:
                    await asyncio.sleep(self.client.config.reconnect_delay * (attempt + 1))
        
        console.print("[red]❌ All connection attempts failed[/red]")
        return False
    
    async def subscribe(self, topics: List[str]) -> bool:
        """Subscribe to topics"""
        if not self.websocket:
            return False
        
        try:
            subscription = {"op": "subscribe", "args": topics}
            await self.websocket.send(orjson.dumps(subscription).decode())
            console.print(f"[green]✓ Subscribed to: {topics}[/green]")
            return True
        except Exception as e:
            console.print(f"[red]Subscription failed: {e}[/red]")
            return False
    
    async def listen(self, callback) -> None:
        """Listen with automatic reconnection"""
        while self.running:
            try:
                if not self.websocket:
                    if not await self.connect_with_retry():
                        await asyncio.sleep(30)  # Wait before trying again
                        continue
                
                # Listen for messages
                async for message in self.websocket:
                    try:
                        data = orjson.loads(message)
                        
                        # Skip ping/pong and subscription confirmations
                        if data.get("op") in ["pong", "subscribe"]:
                            continue
                        
                        # Process data messages
                        if "topic" in data and "data" in data:
                            await callback(data)
                            
                    except Exception as e:
                        console.print(f"[yellow]Message processing error: {e}[/yellow]")
                
            except websockets.exceptions.ConnectionClosed:
                console.print("[yellow]WebSocket disconnected, reconnecting...[/yellow]")
                self.websocket = None
                await asyncio.sleep(5)
                
            except Exception as e:
                console.print(f"[red]WebSocket error: {e}[/red]")
                self.websocket = None
                await asyncio.sleep(10)
    
    async def close(self):
        """Close WebSocket connection"""
        self.running = False
        if self.websocket:
            await self.websocket.close()

# ==============================================================================
# CLOUD DATA PROCESSOR
# ==============================================================================

class CloudDataProcessor:
    """
    Cloud-optimized data processor with memory management
    """
    
    def __init__(self, client: CloudBybitV5Client, data_store: InMemoryDataStore):
        self.client = client
        self.data_store = data_store
        self.websocket = CloudWebSocket(client)
        
        # Memory-efficient data storage
        self.price_data = deque(maxlen=client.config.max_price_history)
        self.orderbook_data = {}
        self.recent_trades = deque(maxlen=client.config.max_trade_history)
        self.last_update = 0
        
        # Performance tracking
        self.message_count = 0
        self.error_count = 0
    
    async def start_data_feed(self, symbol: str = "BTCUSDT"):
        """Start optimized data feed"""
        console.print(f"[blue]Starting cloud data feed for {symbol}[/blue]")
        
        # Subscribe to essential topics only
        topics = [
            f"orderbook.25.{symbol}",
            f"publicTrade.{symbol}",
            f"tickers.{symbol}"
        ]
        
        if await self.websocket.subscribe(topics):
            await self.websocket.listen(self._process_message)
    
    async def _process_message(self, data: Dict):
        """Process WebSocket messages efficiently"""
        try:
            self.message_count += 1
            topic = data.get("topic", "")
            ws_data = data.get("data")
            
            if "orderbook" in topic:
                await self._process_orderbook(ws_data)
            elif "publicTrade" in topic:
                await self._process_trades(ws_data)
            elif "tickers" in topic:
                await self._process_ticker(ws_data)
            
            # Cache market data
            if self.orderbook_data:
                await self.data_store.cache_market_data("BTCUSDT", {
                    'orderbook': self.orderbook_data,
                    'trades_count': len(self.recent_trades),
                    'last_update': self.last_update
                })
        
        except Exception as e:
            self.error_count += 1
            console.print(f"[red]Message processing error: {e}[/red]")
    
    async def _process_orderbook(self, data: Dict):
        """Process orderbook updates"""
        if isinstance(data, dict):
            bids = data.get("b", [])
            asks = data.get("a", [])
            
            if bids and asks:
                self.orderbook_data = {
                    'bids': [[float(b[0]), float(b[1])] for b in bids[:25]],
                    'asks': [[float(a[0]), float(a[1])] for a in asks[:25]],
                    'timestamp': time.time()
                }
                self.last_update = time.time()
    
    async def _process_trades(self, data: List):
        """Process trade updates"""
        if isinstance(data, list):
            for trade in data:
                trade_data = {
                    'timestamp': int(trade.get('T', 0)) / 1000,
                    'price': float(trade.get('p', 0)),
                    'volume': float(trade.get('v', 0)),
                    'side': trade.get('S', '')
                }
                self.recent_trades.append(trade_data)
    
    async def _process_ticker(self, data: Dict):
        """Process ticker updates"""
        if isinstance(data, dict):
            price = float(data.get('lastPrice', 0))
            volume = float(data.get('volume24h', 0))
            
            if price > 0:
                self.price_data.append({
                    'timestamp': time.time(),
                    'price': price,
                    'volume': volume
                })
                self.last_update = time.time()
    
    def get_volume_analysis(self, minutes: int = 5) -> Dict:
        """Get volume analysis from recent trades"""
        if not self.recent_trades:
            return {}
        
        cutoff_time = time.time() - (minutes * 60)
        recent = [t for t in self.recent_trades if t['timestamp'] > cutoff_time]
        
        if not recent:
            return {}
        
        total_volume = sum(t['volume'] for t in recent)
        buy_volume = sum(t['volume'] for t in recent if t['side'] == 'Buy')
        sell_volume = sum(t['volume'] for t in recent if t['side'] == 'Sell')
        
        return {
            'total_volume': total_volume,
            'buy_volume': buy_volume,
            'sell_volume': sell_volume,
            'buy_sell_ratio': buy_volume / sell_volume if sell_volume > 0 else 0,
            'trade_count': len(recent)
        }

# ==============================================================================
# CLOUD WHALE DETECTOR
# ==============================================================================

class CloudWhaleDetector:
    """
    Optimized whale detector for cloud deployment
    """
    
    def __init__(self, data_processor: CloudDataProcessor, data_store: InMemoryDataStore):
        self.data_processor = data_processor
        self.data_store = data_store
        self.detection_count = 0
    
    @njit(cache=True, fastmath=True, parallel=True)
    def _fast_analysis(self, bids: np.ndarray, asks: np.ndarray) -> np.ndarray:
        """Ultra-fast orderbook analysis"""
        if len(bids) == 0 or len(asks) == 0:
            return np.zeros(6)
        
        results = np.zeros(6)
        
        for i in prange(6):
            if i == 0:  # Spread
                results[i] = (asks[0, 0] - bids[0, 0]) / bids[0, 0]
            elif i == 1:  # Imbalance
                bid_vol = bids[0, 1]
                ask_vol = asks[0, 1]
                total_vol = bid_vol + ask_vol
                if total_vol > 0:
                    results[i] = (bid_vol - ask_vol) / total_vol
            elif i == 2:  # Large order ratio
                if len(bids) >= 5:
                    avg_size = np.mean(bids[:5, 1])
                    max_size = np.max(bids[:5, 1])
                    if avg_size > 0:
                        results[i] = max_size / avg_size
            elif i == 3:  # Depth concentration
                if len(bids) >= 10:
                    top3 = np.sum(bids[:3, 1])
                    total = np.sum(bids[:10, 1])
                    if total > 0:
                        results[i] = top3 / total
            elif i == 4:  # Price impact
                if len(bids) >= 5:
                    vwap = np.sum(bids[:5, 0] * bids[:5, 1]) / np.sum(bids[:5, 1])
                    results[i] = abs(bids[0, 0] - vwap) / bids[0, 0]
            elif i == 5:  # Liquidity density
                if len(bids) >= 10 and len(asks) >= 10:
                    total_liq = np.sum(bids[:10, 1]) + np.sum(asks[:10, 1])
                    price_range = asks[9, 0] - bids[9, 0]
                    if price_range > 0:
                        results[i] = total_liq / price_range
        
        return results
    
    async def detect_whale_activity(self) -> Dict:
        """Detect whale activity with caching"""
        self.detection_count += 1
        
        # Check cache first
        cache_key = f"detection_{int(time.time() // 10)}"  # 10-second cache
        cached_result = await self.data_store.get_cached_signal(cache_key)
        if cached_result:
            return cached_result
        
        # Get fresh data
        orderbook = self.data_processor.orderbook_data
        if not orderbook:
            return {'detected': False, 'confidence': 0.0, 'reason': 'No orderbook data'}
        
        volume_analysis = self.data_processor.get_volume_analysis()
        
        # Prepare data for analysis
        bids = np.array(orderbook['bids'][:25], dtype=np.float64)
        asks = np.array(orderbook['asks'][:25], dtype=np.float64)
        
        # Fast analysis
        metrics = self._fast_analysis(bids, asks)
        
        # Calculate confidence
        confidence = 0.0
        signals = []
        
        # Imbalance check
        imbalance = abs(metrics[1])
        if imbalance > 0.3:
            confidence += 0.3
            signals.append(f"Imbalance: {imbalance:.3f}")
        
        # Large order check
        large_order_ratio = metrics[2]
        if large_order_ratio > 3.0:
            confidence += 0.25
            signals.append(f"Large order: {large_order_ratio:.2f}x")
        
        # Volume analysis
        if volume_analysis:
            buy_sell_ratio = volume_analysis.get('buy_sell_ratio', 1.0)
            if buy_sell_ratio > 2.5 or buy_sell_ratio < 0.4:
                confidence += 0.25
                signals.append(f"Volume ratio: {buy_sell_ratio:.2f}")
        
        # Spread + volume check
        spread = metrics[0]
        if spread < 0.0005 and volume_analysis.get('total_volume', 0) > 1000:
            confidence += 0.2
            signals.append(f"Tight spread: {spread:.5f}")
        
        whale_detected = confidence > 0.6
        
        result = {
            'detected': whale_detected,
            'confidence': min(1.0, confidence),
            'timestamp': time.time(),
            'signals': signals,
            'metrics': metrics.tolist(),
            'volume_analysis': volume_analysis,
            'market_data': {
                'spread': spread,
                'mid_price': (bids[0, 0] + asks[0, 0]) / 2 if len(bids) > 0 and len(asks) > 0 else 0
            }
        }
        
        # Cache result
        await self.data_store.cache_signal(cache_key, result, ttl=10)
        
        return result

# ==============================================================================
# MAIN CLOUD WHALE HUNTER
# ==============================================================================

class CloudWhaleHunter:
    """
    Cloud-optimized whale hunter (No Redis required)
    """
    
    def __init__(self, config: CloudConfig):
        self.config = config
        self.data_store = InMemoryDataStore()
        self.client = CloudBybitV5Client(config)
        self.data_processor = CloudDataProcessor(self.client, self.data_store)
        self.whale_detector = CloudWhaleDetector(self.data_processor, self.data_store)
        
        self.running = False
        self.start_time = time.time()
        self.whale_count = 0
        
        console.print("[bold green]🐋 Cloud Whale Hunter Initialized (No Redis)[/bold green]")
    
    async def test_connection(self) -> bool:
        """Test API connection"""
        console.print("[blue]Testing cloud connection...[/blue]")
        
        try:
            ticker = await self.client.get_ticker("BTCUSDT")
            if ticker:
                price = ticker.get('lastPrice', 'N/A')
                console.print(f"[green]✓ BTC Price: ${price}[/green]")
                return True
        except Exception as e:
            console.print(f"[red]✗ Connection failed: {e}[/red]")
        
        return False
    
    async def start_hunting(self, symbol: str = "BTCUSDT"):
        """Start cloud whale hunting"""
        if not await self.test_connection():
            console.print("[red]Connection test failed[/red]")
            return
        
        self.running = True
        console.print(f"[bold blue]🚀 Starting cloud whale hunting for {symbol}[/bold blue]")
        
        # Start all tasks
        tasks = [
            asyncio.create_task(self.data_processor.start_data_feed(symbol)),
            asyncio.create_task(self._detection_loop()),
            asyncio.create_task(self._monitoring_loop()),
            asyncio.create_task(self._cleanup_loop())
        ]
        
        try:
            await asyncio.gather(*tasks)
        except KeyboardInterrupt:
            console.print("[yellow]Stopping cloud whale hunter...[/yellow]")
        finally:
            self.running = False
            await self.data_processor.websocket.close()
    
    async def _detection_loop(self):
        """Main detection loop"""
        while self.running:
            try:
                if time.time() - self.data_processor.last_update < 60:
                    result = await self.whale_detector.detect_whale_activity()
                    
                    if result['detected']:
                        self.whale_count += 1
                        await self._display_whale_detection(result)
                    elif self.whale_detector.detection_count % 30 == 0:
                        console.print(f"[dim]Scanning... Confidence: {result['confidence']:.2f}[/dim]")
                
                await asyncio.sleep(self.config.analysis_interval)
                
            except Exception as e:
                console.print(f"[red]Detection error: {e}[/red]")
                await asyncio.sleep(5)
    
    async def _display_whale_detection(self, result: Dict):
        """Display whale detection with rich formatting"""
        confidence = result['confidence']
        signals = result['signals']
        market_data = result['market_data']
        
        # Main alert
        console.print(f"\n[bold red]🐋 WHALE DETECTED! Confidence: {confidence:.2f}[/bold red]")
        
        # Signals table
        if signals:
            table = Table(title="Whale Signals", show_header=False, border_style="red")
            table.add_column("Signal", style="cyan")
            for signal in signals:
                table.add_row(signal)
            console.print(table)
        
        # Market info
        mid_price = market_data.get('mid_price', 0)
        spread = market_data.get('spread', 0)
        console.print(f"[green]Price: ${mid_price:.2f} | Spread: {spread*100:.3f}%[/green]\n")
    
    async def _monitoring_loop(self):
        """System monitoring"""
        while self.running:
            try:
                if self.whale_detector.detection_count % 150 == 0:  # Every ~5 minutes
                    await self._display_performance_stats()
                
                await asyncio.sleep(60)  # Check every minute
                
            except Exception as e:
                console.print(f"[red]Monitoring error: {e}[/red]")
                await asyncio.sleep(30)
    
    async def _display_performance_stats(self):
        """Display performance statistics"""
        uptime = time.time() - self.start_time
        cache_stats = self.data_store.get_cache_stats()
        
        table = Table(title="Cloud Performance Stats")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")
        
        table.add_row("Uptime", f"{uptime/60:.1f} min")
        table.add_row("Detections", str(self.whale_detector.detection_count))
        table.add_row("Whales Found", str(self.whale_count))
        table.add_row("Messages", str(self.data_processor.message_count))
        table.add_row("Cache Hit Rate", f"{cache_stats['hit_rate']:.1f}%")
        table.add_row("Cache Size", str(cache_stats['signal_cache_size']))
        
        console.print(table)
    
    async def _cleanup_loop(self):
        """Periodic cleanup for memory management"""
        while self.running:
            try:
                # Clean up caches
                self.data_store.cleanup()
                
                # Log cleanup
                console.print("[dim]🧹 Memory cleanup completed[/dim]")
                
                await asyncio.sleep(self.config.cleanup_interval)
                
            except Exception as e:
                console.print(f"[red]Cleanup error: {e}[/red]")
                await asyncio.sleep(60)

# ==============================================================================
# MAIN ENTRY POINT
# ==============================================================================

async def main():
    """Main entry point for cloud deployment"""
    console.print("""
[bold blue]
🐋 CLOUD WHALE HUNTER - NO REDIS REQUIRED 🐋
============================================
✓ Cloud-optimized architecture
✓ In-memory caching (LRU)
✓ No external dependencies
✓ Memory-efficient design
✓ Auto-reconnection logic
✓ Performance monitoring
[/bold blue]
    """)
    
    # Cloud configuration
    config = CloudConfig(
        testnet=True,           # Safe for testing
        max_memory_mb=512,      # Cloud-friendly
        analysis_interval=2.0   # Reasonable frequency
    )
    
    hunter = CloudWhaleHunter(config)
    
    try:
        await hunter.start_hunting("BTCUSDT")
    except Exception as e:
        console.print(f"[bold red]Error: {e}[/bold red]")

if __name__ == "__main__":
    console.print("🚀 Starting Cloud Whale Hunter (Redis-Free)...")
    
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]👋 Cloud whale hunting stopped[/yellow]")
    except Exception as e:
        console.print(f"\n[red]💥 Error: {e}[/red]")
        console.print("[blue]💡 Install: pip install pybit websockets polars orjson numba uvloop rich[/blue]")