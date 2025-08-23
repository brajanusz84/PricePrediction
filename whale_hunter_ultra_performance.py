"""
WHALE HUNTER - Ultra Performance Version
=======================================
Uses ALL high-performance libraries for maximum speed:
- uvloop: 2x faster asyncio
- polars: 10-100x faster than pandas  
- orjson: 5-10x faster JSON
- numba + prange: parallel processing
- httpx: better HTTP client
- bottleneck: faster aggregations
- rich: beautiful logging
"""

# Performance imports - Install order matters!
import uvloop  # Must be first - faster event loop
uvloop.install()  # Install immediately

import asyncio
import time
import numpy as np
import polars as pl  # 10-100x faster than pandas
import orjson  # 5-10x faster than json
import bottleneck as bn  # 2-3x faster aggregations
import numexpr as ne  # Fast numerical expressions
from numba import njit, prange  # Parallel processing
import httpx  # Better than aiohttp
import msgpack  # Faster than JSON for internal data
from rich.console import Console
from rich.table import Table
from rich.progress import track
from rich import print as rprint
import psutil  # System monitoring
from memory_profiler import profile
import redis.asyncio as redis  # Fast caching
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from collections import deque
import hashlib
from concurrent.futures import ThreadPoolExecutor
from loky import ProcessPoolExecutor  # Better than standard

# Beautiful console
console = Console()

# ==============================================================================
# HIGH-PERFORMANCE CONFIGURATION
# ==============================================================================

@dataclass
class PerformanceConfig:
    """Performance-optimized configuration"""
    # Threading and processing
    cpu_workers: int = psutil.cpu_count()
    io_workers: int = min(32, psutil.cpu_count() * 2)
    
    # Memory management  
    max_memory_mb: int = 1000
    cache_size: int = 10000
    
    # Network optimization
    http_connections: int = 100
    http_timeout: float = 5.0
    websocket_queue_size: int = 1000
    
    # Data processing
    polars_thread_pool_size: int = psutil.cpu_count()
    numba_cache: bool = True
    
    # Performance intervals (all in seconds)
    data_interval: float = 0.1      # 10 Hz data collection
    analysis_interval: float = 0.2  # 5 Hz analysis
    risk_interval: float = 0.1      # 10 Hz risk checks

# ==============================================================================
# ULTRA-FAST NUMBA FUNCTIONS
# ==============================================================================

@njit(cache=True, fastmath=True, parallel=True)
def ultra_fast_technical_analysis(prices: np.ndarray, volumes: np.ndarray) -> np.ndarray:
    """
    All technical indicators computed in parallel with numba
    Returns: [sma20, ema12, ema26, rsi, volume_ratio, momentum]
    """
    n = len(prices)
    if n < 50:
        return np.zeros(6)
    
    results = np.zeros(6)
    
    # Parallel computation of different indicators
    for i in prange(6):
        if i == 0:  # SMA 20
            if n >= 20:
                results[i] = np.mean(prices[-20:])
                
        elif i == 1:  # EMA 12
            if n >= 12:
                alpha = 2.0 / (12 + 1)
                ema = prices[0]
                for j in range(1, min(n, 50)):
                    ema = alpha * prices[j] + (1 - alpha) * ema
                results[i] = ema
                
        elif i == 2:  # EMA 26  
            if n >= 26:
                alpha = 2.0 / (26 + 1)
                ema = prices[0]
                for j in range(1, min(n, 50)):
                    ema = alpha * prices[j] + (1 - alpha) * ema
                results[i] = ema
                
        elif i == 3:  # RSI approximation
            if n >= 14:
                recent_prices = prices[-14:]
                gains = 0.0
                losses = 0.0
                for j in range(1, 14):
                    diff = recent_prices[j] - recent_prices[j-1]
                    if diff > 0:
                        gains += diff
                    else:
                        losses -= diff
                
                if losses > 0:
                    rs = gains / losses
                    results[i] = 100 - (100 / (1 + rs))
                else:
                    results[i] = 100
                    
        elif i == 4:  # Volume ratio
            if n >= 20:
                recent_vol = np.mean(volumes[-5:])
                avg_vol = np.mean(volumes[-20:])
                if avg_vol > 0:
                    results[i] = recent_vol / avg_vol
                    
        elif i == 5:  # Price momentum
            if n >= 10:
                results[i] = (prices[-1] - prices[-10]) / prices[-10]
    
    return results

@njit(cache=True, fastmath=True, parallel=True)
def ultra_fast_orderbook_analysis(bids: np.ndarray, asks: np.ndarray) -> np.ndarray:
    """
    Ultra-fast orderbook analysis with parallel processing
    Returns: [spread, imbalance, depth_ratio, price_impact, liquidity_score]
    """
    if len(bids) == 0 or len(asks) == 0:
        return np.zeros(5)
    
    results = np.zeros(5)
    
    for i in prange(5):
        if i == 0:  # Spread
            results[i] = (asks[0, 0] - bids[0, 0]) / bids[0, 0]
            
        elif i == 1:  # Imbalance
            bid_vol = bids[0, 1]
            ask_vol = asks[0, 1]
            total_vol = bid_vol + ask_vol
            if total_vol > 0:
                results[i] = (bid_vol - ask_vol) / total_vol
                
        elif i == 2:  # Depth ratio (top 3 vs total)
            if len(bids) >= 5 and len(asks) >= 5:
                top3_bid = np.sum(bids[:3, 1])
                total_bid = np.sum(bids[:5, 1])
                if total_bid > 0:
                    results[i] = top3_bid / total_bid
                    
        elif i == 3:  # Price impact
            if len(bids) >= 3:
                weighted_price = np.sum(bids[:3, 0] * bids[:3, 1]) / np.sum(bids[:3, 1])
                results[i] = abs(bids[0, 0] - weighted_price) / bids[0, 0]
                
        elif i == 4:  # Liquidity score
            if len(bids) >= 5 and len(asks) >= 5:
                total_liquidity = np.sum(bids[:5, 1]) + np.sum(asks[:5, 1])
                price_range = asks[4, 0] - bids[4, 0]
                if price_range > 0:
                    results[i] = total_liquidity / price_range
    
    return results

# ==============================================================================
# POLARS-POWERED DATA ENGINE
# ==============================================================================

class UltraFastDataEngine:
    """
    Data engine using Polars for 10-100x performance vs pandas
    """
    
    def __init__(self, config: PerformanceConfig):
        self.config = config
        
        # Set Polars thread pool
        pl.Config.set_thread_pool_size(config.polars_thread_pool_size)
        
        # Main DataFrame - uses Polars lazy evaluation
        self.market_data = pl.DataFrame(schema={
            'timestamp': pl.Float64,
            'price': pl.Float64,
            'volume': pl.Float64,
            'bid': pl.Float64,
            'ask': pl.Float64
        }).lazy()
        
        # Keep only recent data in memory
        self.max_rows = 10000
        
    def add_market_data(self, timestamp: float, price: float, volume: float, 
                       bid: float, ask: float) -> None:
        """Add new market data point"""
        new_row = pl.DataFrame({
            'timestamp': [timestamp],
            'price': [price], 
            'volume': [volume],
            'bid': [bid],
            'ask': [ask]
        }).lazy()
        
        # Concatenate and keep only recent data
        self.market_data = pl.concat([self.market_data, new_row]).tail(self.max_rows)
    
    def calculate_advanced_indicators(self) -> Dict[str, float]:
        """Calculate advanced technical indicators using Polars"""
        try:
            # Collect only what we need for computation
            df = self.market_data.select([
                'timestamp', 'price', 'volume'
            ]).collect()
            
            if len(df) < 50:
                return {}
            
            # Use Polars expressions for blazing fast calculations
            indicators = df.select([
                # Moving averages
                pl.col('price').rolling_mean(window_size=20).alias('sma_20'),
                pl.col('price').rolling_mean(window_size=50).alias('sma_50'),
                pl.col('price').ewm_mean(span=12).alias('ema_12'),
                pl.col('price').ewm_mean(span=26).alias('ema_26'),
                
                # Volume indicators
                pl.col('volume').rolling_mean(window_size=20).alias('vol_avg'),
                pl.col('volume').rolling_std(window_size=20).alias('vol_std'),
                
                # Price changes
                pl.col('price').pct_change().alias('returns'),
                pl.col('price').diff().alias('price_change'),
                
                # VWAP calculation
                (pl.col('price') * pl.col('volume')).rolling_sum(window_size=20).alias('pv_sum'),
                pl.col('volume').rolling_sum(window_size=20).alias('v_sum')
            ]).with_columns([
                # VWAP
                (pl.col('pv_sum') / pl.col('v_sum')).alias('vwap'),
                
                # MACD
                (pl.col('ema_12') - pl.col('ema_26')).alias('macd'),
                
                # Volume ratio
                (pl.col('volume') / pl.col('vol_avg')).alias('volume_ratio'),
                
                # Bollinger Bands position
                ((pl.col('price') - pl.col('sma_20')) / pl.col('vol_std')).alias('bb_position')
            ])
            
            # Get latest values
            latest = indicators.tail(1).to_dicts()[0]
            
            # Filter out None values and return
            return {k: v for k, v in latest.items() if v is not None and not np.isnan(v)}
            
        except Exception as e:
            console.print(f"[red]Polars calculation error: {e}[/red]")
            return {}
    
    def get_volume_profile(self, bins: int = 20) -> Dict[str, float]:
        """Ultra-fast volume profile using Polars"""
        try:
            df = self.market_data.collect()
            if len(df) < 100:
                return {}
            
            # Create price bins and aggregate volume
            price_min = df['price'].min()
            price_max = df['price'].max()
            bin_size = (price_max - price_min) / bins
            
            if bin_size <= 0:
                return {}
            
            volume_profile = df.with_columns([
                ((pl.col('price') - price_min) // bin_size).cast(pl.Int32).alias('price_bin')
            ]).group_by('price_bin').agg([
                pl.col('volume').sum().alias('total_volume'),
                pl.col('price').mean().alias('avg_price'),
                pl.count().alias('count')
            ]).sort('total_volume', descending=True)
            
            if len(volume_profile) == 0:
                return {}
            
            # High volume node
            hvn = volume_profile.head(1).to_dicts()[0]
            
            return {
                'hvn_price': hvn['avg_price'],
                'hvn_volume': hvn['total_volume'],
                'hvn_trades': hvn['count'],
                'total_bins': len(volume_profile)
            }
            
        except Exception as e:
            console.print(f"[red]Volume profile error: {e}[/red]")
            return {}

# ==============================================================================
# ULTRA-FAST HTTP CLIENT
# ==============================================================================

class UltraFastAPIClient:
    """High-performance API client using httpx"""
    
    def __init__(self, config: PerformanceConfig):
        self.config = config
        self.client = None
        
    async def __aenter__(self):
        """Async context manager entry"""
        self.client = httpx.AsyncClient(
            limits=httpx.Limits(
                max_connections=self.config.http_connections,
                max_keepalive_connections=20
            ),
            timeout=httpx.Timeout(self.config.http_timeout),
            http2=True,  # Enable HTTP/2
            headers={
                'User-Agent': 'WhaleHunter/2.0',
                'Accept': 'application/json',
                'Accept-Encoding': 'gzip, deflate'
            }
        )
        return self
        
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        if self.client:
            await self.client.aclose()
    
    async def get_market_data(self, symbol: str = "BTCUSDT") -> Optional[Dict]:
        """Get market data with ultra-fast JSON parsing"""
        try:
            response = await self.client.get(
                f"https://api.binance.com/api/v3/ticker/bookTicker?symbol={symbol}"
            )
            
            if response.status_code == 200:
                # Use orjson for 5-10x faster JSON parsing
                data = orjson.loads(response.content)
                return {
                    'symbol': data['symbol'],
                    'bid': float(data['bidPrice']),
                    'ask': float(data['askPrice']),
                    'bid_qty': float(data['bidQty']),
                    'ask_qty': float(data['askQty']),
                    'timestamp': time.time()
                }
            
        except Exception as e:
            console.print(f"[red]API error: {e}[/red]")
        
        return None

# ==============================================================================
# REDIS CACHE FOR ULTRA-FAST DATA ACCESS
# ==============================================================================

class UltraFastCache:
    """Redis-based cache for ultra-fast data access"""
    
    def __init__(self):
        self.redis_client = None
        
    async def connect(self, url: str = "redis://localhost:6379"):
        """Connect to Redis"""
        try:
            self.redis_client = redis.from_url(url, decode_responses=False)
            await self.redis_client.ping()
            console.print("[green]✓ Redis cache connected[/green]")
        except Exception as e:
            console.print(f"[yellow]⚠ Redis not available: {e}[/yellow]")
            self.redis_client = None
    
    async def cache_signal(self, signal_id: str, data: Dict, ttl: int = 300):
        """Cache signal data"""
        if self.redis_client:
            try:
                # Use msgpack for faster serialization than JSON
                packed_data = msgpack.packb(data)
                await self.redis_client.setex(f"signal:{signal_id}", ttl, packed_data)
            except Exception as e:
                console.print(f"[yellow]Cache write error: {e}[/yellow]")
    
    async def get_cached_signal(self, signal_id: str) -> Optional[Dict]:
        """Get cached signal data"""
        if self.redis_client:
            try:
                packed_data = await self.redis_client.get(f"signal:{signal_id}")
                if packed_data:
                    return msgpack.unpackb(packed_data)
            except Exception as e:
                console.print(f"[yellow]Cache read error: {e}[/yellow]")
        return None

# ==============================================================================
# MAIN ULTRA-PERFORMANCE BOT
# ==============================================================================

class UltraPerformanceWhaleHunter:
    """
    Ultimate performance whale hunter using all optimization libraries
    """
    
    def __init__(self):
        self.config = PerformanceConfig()
        self.data_engine = UltraFastDataEngine(self.config)
        self.cache = UltraFastCache()
        
        # Performance monitoring
        self.process = psutil.Process()
        self.start_time = time.time()
        self.cycle_count = 0
        
        console.print("[bold green]🚀 Ultra Performance Whale Hunter Initialized[/bold green]")
        self._print_system_info()
    
    def _print_system_info(self):
        """Print system performance info"""
        table = Table(title="System Performance Info")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")
        
        table.add_row("CPU Cores", str(psutil.cpu_count()))
        table.add_row("Memory Total", f"{psutil.virtual_memory().total // (1024**3)} GB")
        table.add_row("CPU Workers", str(self.config.cpu_workers))
        table.add_row("IO Workers", str(self.config.io_workers))
        table.add_row("HTTP Connections", str(self.config.http_connections))
        table.add_row("Cache Size", str(self.config.cache_size))
        
        console.print(table)
    
    @profile  # Memory profiling decorator
    async def ultra_fast_analysis(self, market_data: Dict) -> Dict:
        """Ultra-fast market analysis using all performance libraries"""
        analysis_start = time.time()
        
        # Add data to Polars engine
        self.data_engine.add_market_data(
            market_data['timestamp'],
            (market_data['bid'] + market_data['ask']) / 2,  # Mid price
            market_data['bid_qty'] + market_data['ask_qty'], # Total volume
            market_data['bid'],
            market_data['ask']
        )
        
        # Get technical indicators from Polars (blazing fast)
        polars_indicators = self.data_engine.calculate_advanced_indicators()
        
        # Get volume profile
        volume_profile = self.data_engine.get_volume_profile()
        
        # Prepare data for Numba functions
        try:
            df = self.data_engine.market_data.collect()
            if len(df) >= 50:
                prices = df['price'].to_numpy().astype(np.float64)
                volumes = df['volume'].to_numpy().astype(np.float64)
                
                # Ultra-fast technical analysis with Numba
                numba_indicators = ultra_fast_technical_analysis(prices, volumes)
                
                # Orderbook analysis
                bids = np.array([[market_data['bid'], market_data['bid_qty']]], dtype=np.float64)
                asks = np.array([[market_data['ask'], market_data['ask_qty']]], dtype=np.float64)
                orderbook_metrics = ultra_fast_orderbook_analysis(bids, asks)
            else:
                numba_indicators = np.zeros(6)
                orderbook_metrics = np.zeros(5)
        except Exception as e:
            console.print(f"[red]Numba analysis error: {e}[/red]")
            numba_indicators = np.zeros(6)
            orderbook_metrics = np.zeros(5)
        
        # Combine all analysis results
        analysis_result = {
            'timestamp': market_data['timestamp'],
            'polars_indicators': polars_indicators,
            'numba_indicators': numba_indicators.tolist(),
            'orderbook_metrics': orderbook_metrics.tolist(),
            'volume_profile': volume_profile,
            'analysis_time_ms': (time.time() - analysis_start) * 1000,
            'market_data': market_data
        }
        
        # Cache the result
        signal_id = hashlib.md5(str(market_data['timestamp']).encode()).hexdigest()[:8]
        await self.cache.cache_signal(signal_id, analysis_result)
        
        return analysis_result
    
    async def performance_monitoring_loop(self):
        """Monitor system performance"""
        while True:
            try:
                # Get system metrics
                cpu_percent = self.process.cpu_percent()
                memory_mb = self.process.memory_info().rss / (1024 * 1024)
                
                # Log performance every 30 seconds
                if self.cycle_count % 300 == 0:  # Every 5 minutes at 0.1s intervals
                    uptime = time.time() - self.start_time
                    
                    table = Table(title="Performance Metrics")
                    table.add_column("Metric", style="cyan")
                    table.add_column("Value", style="green")
                    
                    table.add_row("Uptime", f"{uptime:.1f}s")
                    table.add_row("Cycles", str(self.cycle_count))
                    table.add_row("Cycles/sec", f"{self.cycle_count/uptime:.1f}")
                    table.add_row("CPU Usage", f"{cpu_percent:.1f}%")
                    table.add_row("Memory", f"{memory_mb:.1f} MB")
                    table.add_row("Data Points", str(len(self.data_engine.market_data.collect())))
                    
                    console.print(table)
                
                # Alert on high resource usage
                if cpu_percent > 80:
                    rprint(f"[bold red]⚠ HIGH CPU: {cpu_percent:.1f}%[/bold red]")
                if memory_mb > self.config.max_memory_mb:
                    rprint(f"[bold red]⚠ HIGH MEMORY: {memory_mb:.1f} MB[/bold red]")
                
                await asyncio.sleep(self.config.risk_interval)
                
            except Exception as e:
                console.print(f"[red]Performance monitoring error: {e}[/red]")
                await asyncio.sleep(1)
    
    async def main_ultra_fast_loop(self):
        """Main ultra-fast trading loop"""
        console.print("[bold blue]🔥 Starting Ultra-Fast Trading Loop[/bold blue]")
        
        # Connect to cache
        await self.cache.connect()
        
        # Start performance monitoring
        perf_task = asyncio.create_task(self.performance_monitoring_loop())
        
        try:
            async with UltraFastAPIClient(self.config) as api_client:
                
                while True:
                    loop_start = time.time()
                    self.cycle_count += 1
                    
                    # Get market data with ultra-fast HTTP
                    market_data = await api_client.get_market_data()
                    
                    if market_data:
                        # Ultra-fast analysis
                        analysis = await self.ultra_fast_analysis(market_data)
                        
                        # Simple signal detection based on analysis
                        signal_strength = self._calculate_signal_strength(analysis)
                        
                        if signal_strength > 0.7:
                            rprint(f"[bold green]🐋 WHALE SIGNAL: {signal_strength:.2f}[/bold green]")
                            # Here would be trade execution logic
                        
                        # Log every 100 cycles for performance tracking
                        if self.cycle_count % 100 == 0:
                            loop_time = (time.time() - loop_start) * 1000
                            console.print(f"Cycle {self.cycle_count}: {loop_time:.1f}ms")
                    
                    # Ultra-fast sleep
                    await asyncio.sleep(self.config.data_interval)
                    
        except KeyboardInterrupt:
            console.print("[yellow]Stopping ultra-fast loop...[/yellow]")
        finally:
            perf_task.cancel()
    
    def _calculate_signal_strength(self, analysis: Dict) -> float:
        """Calculate signal strength from analysis"""
        try:
            polars_data = analysis.get('polars_indicators', {})
            numba_data = analysis.get('numba_indicators', [])
            orderbook_data = analysis.get('orderbook_metrics', [])
            
            signal = 0.0
            
            # Polars indicators
            if polars_data:
                volume_ratio = polars_data.get('volume_ratio', 1.0)
                if volume_ratio > 2.0:  # High volume
                    signal += 0.3
                
                macd = polars_data.get('macd', 0)
                if abs(macd) > 100:  # Strong MACD
                    signal += 0.2
            
            # Numba indicators  
            if len(numba_data) >= 6:
                rsi = numba_data[3]
                if rsi > 70 or rsi < 30:  # Overbought/oversold
                    signal += 0.2
                
                momentum = numba_data[5]
                if abs(momentum) > 0.01:  # Strong momentum
                    signal += 0.2
            
            # Orderbook metrics
            if len(orderbook_data) >= 5:
                imbalance = orderbook_data[1]
                if abs(imbalance) > 0.3:  # Strong imbalance
                    signal += 0.3
            
            return min(1.0, signal)
            
        except Exception as e:
            console.print(f"[red]Signal calculation error: {e}[/red]")
            return 0.0

# ==============================================================================
# MAIN EXECUTION
# ==============================================================================

async def main():
    """Main entry point for ultra-performance whale hunter"""
    
    # Display startup banner
    console.print("""
[bold blue]
🚀 WHALE HUNTER - ULTRA PERFORMANCE EDITION 🚀
===============================================
✓ uvloop: 2x faster asyncio
✓ polars: 10-100x faster DataFrames  
✓ orjson: 5-10x faster JSON
✓ numba: Parallel JIT compilation
✓ httpx: Advanced HTTP/2 client
✓ redis: Ultra-fast caching
✓ rich: Beautiful terminal output
[/bold blue]
    """)
    
    # Create and run ultra-performance bot
    bot = UltraPerformanceWhaleHunter()
    
    try:
        await bot.main_ultra_fast_loop()
    except Exception as e:
        console.print(f"[bold red]Fatal error: {e}[/bold red]")
    finally:
        console.print("[bold yellow]👋 Ultra Performance Whale Hunter stopped[/bold yellow]")

if __name__ == "__main__":
    # Ensure uvloop is installed and run
    try:
        # Run with maximum performance
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 Stopped by user")
    except Exception as e:
        print(f"💥 Startup error: {e}")
        print("💡 Install requirements: pip install -r requirements_performance.txt")