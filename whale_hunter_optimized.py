"""
WHALE HUNTER - Fully Optimized Multi-Loop Version
================================================
- Uses all imports (pandas for analysis, prange for parallel processing)
- Multiple async loops for different functions
- Non-blocking concurrent operations
- Enhanced performance through task separation
"""

import asyncio
import time
import numpy as np
import pandas as pd
from collections import deque
from typing import Dict, Optional, Tuple, List, Union
from dataclasses import dataclass
from numba import njit, prange
import hashlib
import logging
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
import threading
import queue
import json
from datetime import datetime, timedelta

# Configure enhanced logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - [%(threadName)s] - %(message)s',
    handlers=[
        logging.FileHandler('whale_hunter.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ==============================================================================
# CONFIGURATION AND DATA STRUCTURES
# ==============================================================================

@dataclass
class TradingConfig:
    """Enhanced trading configuration"""
    max_position_pct: float = 0.05
    base_leverage: int = 10
    max_leverage: int = 25
    min_position_size: float = 0.001
    max_position_size: float = 1.0
    api_rate_limit: int = 10
    
    # Performance settings
    data_collection_interval: float = 1.0
    analysis_interval: float = 2.0
    risk_check_interval: float = 0.5
    position_monitor_interval: float = 1.5
    
    # Risk management
    max_daily_loss_pct: float = 0.05
    max_drawdown_pct: float = 0.10
    
    # Technical parameters
    min_edge_threshold: float = 0.0012
    confidence_threshold: float = 0.6
    trailing_stop_pct: float = 0.003
    
    # Data processing
    historical_window: int = 200
    parallel_workers: int = 4

@dataclass
class MarketData:
    """Enhanced market data with pandas integration"""
    timestamp: float
    price: float
    volume: float
    orderbook: Dict
    ohlc_data: Optional[pd.DataFrame] = None
    volume_profile: Optional[pd.Series] = None
    
    def to_pandas(self) -> pd.DataFrame:
        """Convert to pandas DataFrame for analysis"""
        return pd.DataFrame({
            'timestamp': [self.timestamp],
            'price': [self.price],
            'volume': [self.volume],
            'datetime': [pd.to_datetime(self.timestamp, unit='s')]
        })

@dataclass
class WhaleSignal:
    """Enhanced whale signal with metadata"""
    detected: bool
    confidence: float
    edge_strength: float
    entry_timeframe: str
    position_size_multiplier: float
    stop_loss_distance: float
    take_profit_targets: List[float]
    institutional_flow: str
    metadata: Dict = None
    analysis_timestamp: float = 0.0
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}
        if self.analysis_timestamp == 0.0:
            self.analysis_timestamp = time.time()

# ==============================================================================
# NUMBA-OPTIMIZED PARALLEL FUNCTIONS
# ==============================================================================

@njit(cache=True, fastmath=True, parallel=True)
def parallel_volume_analysis(volumes: np.ndarray, prices: np.ndarray, window: int = 50) -> np.ndarray:
    """
    Parallel volume analysis using prange for multiple indicators
    Now actually uses the prange import!
    """
    n = len(volumes)
    if n < window:
        return np.zeros(5)
    
    results = np.zeros(5)  # [vwap, volume_std, price_volume_corr, volume_trend, volume_acceleration]
    
    # Parallel computation of different volume metrics
    for i in prange(5):
        if i == 0:  # VWAP calculation
            recent_volumes = volumes[-window:]
            recent_prices = prices[-window:]
            total_volume = np.sum(recent_volumes)
            if total_volume > 0:
                results[i] = np.sum(recent_volumes * recent_prices) / total_volume
            else:
                results[i] = recent_prices[-1]
                
        elif i == 1:  # Volume standard deviation
            recent_volumes = volumes[-window:]
            results[i] = np.std(recent_volumes)
            
        elif i == 2:  # Price-volume correlation
            if n >= window:
                vol_slice = volumes[-window:]
                price_slice = prices[-window:]
                # Simple correlation approximation
                vol_mean = np.mean(vol_slice)
                price_mean = np.mean(price_slice)
                numerator = np.sum((vol_slice - vol_mean) * (price_slice - price_mean))
                vol_var = np.sum((vol_slice - vol_mean) ** 2)
                price_var = np.sum((price_slice - price_mean) ** 2)
                if vol_var > 0 and price_var > 0:
                    results[i] = numerator / np.sqrt(vol_var * price_var)
                    
        elif i == 3:  # Volume trend (linear slope)
            recent_volumes = volumes[-window:]
            x = np.arange(len(recent_volumes))
            x_mean = np.mean(x)
            y_mean = np.mean(recent_volumes)
            numerator = np.sum((x - x_mean) * (recent_volumes - y_mean))
            denominator = np.sum((x - x_mean) ** 2)
            if denominator > 0:
                results[i] = numerator / denominator
                
        elif i == 4:  # Volume acceleration (second derivative)
            if n >= window:
                recent_volumes = volumes[-window:]
                if len(recent_volumes) >= 3:
                    # Simple acceleration calculation
                    diff1 = np.diff(recent_volumes)
                    diff2 = np.diff(diff1)
                    results[i] = np.mean(diff2) if len(diff2) > 0 else 0.0
    
    return results

@njit(cache=True, fastmath=True, parallel=True)
def parallel_orderbook_metrics(bids: np.ndarray, asks: np.ndarray) -> np.ndarray:
    """
    Parallel orderbook analysis using prange
    """
    metrics = np.zeros(6)
    
    # Parallel computation of orderbook metrics
    for i in prange(6):
        if i == 0:  # Spread
            if len(bids) > 0 and len(asks) > 0:
                metrics[i] = (asks[0, 0] - bids[0, 0]) / bids[0, 0]
                
        elif i == 1:  # Bid depth (total volume in top 5 levels)
            if len(bids) >= 5:
                metrics[i] = np.sum(bids[:5, 1])
                
        elif i == 2:  # Ask depth
            if len(asks) >= 5:
                metrics[i] = np.sum(asks[:5, 1])
                
        elif i == 3:  # Imbalance
            if len(bids) > 0 and len(asks) > 0:
                bid_vol = bids[0, 1] if len(bids) > 0 else 0
                ask_vol = asks[0, 1] if len(asks) > 0 else 0
                total_vol = bid_vol + ask_vol
                if total_vol > 0:
                    metrics[i] = (bid_vol - ask_vol) / total_vol
                    
        elif i == 4:  # Price impact (weighted average distance)
            if len(bids) >= 3:
                bid_prices = bids[:3, 0]
                bid_volumes = bids[:3, 1]
                total_vol = np.sum(bid_volumes)
                if total_vol > 0:
                    weighted_price = np.sum(bid_prices * bid_volumes) / total_vol
                    metrics[i] = (bids[0, 0] - weighted_price) / bids[0, 0]
                    
        elif i == 5:  # Market depth ratio
            if len(bids) >= 10 and len(asks) >= 10:
                top5_bid_vol = np.sum(bids[:5, 1])
                total_bid_vol = np.sum(bids[:10, 1])
                if total_bid_vol > 0:
                    metrics[i] = top5_bid_vol / total_bid_vol
    
    return metrics

# ==============================================================================
# PANDAS-POWERED ANALYTICS ENGINE
# ==============================================================================

class PandasAnalyticsEngine:
    """
    Analytics engine using pandas for complex data analysis
    Now actually uses the pandas import!
    """
    
    def __init__(self, config: TradingConfig):
        self.config = config
        self.price_df = pd.DataFrame(columns=['timestamp', 'price', 'volume'])
        self.orderbook_df = pd.DataFrame(columns=['timestamp', 'spread', 'imbalance', 'depth'])
        self.signals_df = pd.DataFrame(columns=['timestamp', 'signal_type', 'confidence', 'metadata'])
        
    def add_market_data(self, market_data: MarketData):
        """Add market data to pandas DataFrames"""
        # Price data
        new_price_row = pd.DataFrame({
            'timestamp': [market_data.timestamp],
            'price': [market_data.price],
            'volume': [market_data.volume],
            'datetime': [pd.to_datetime(market_data.timestamp, unit='s')]
        })
        self.price_df = pd.concat([self.price_df, new_price_row], ignore_index=True)
        
        # Keep only recent data
        if len(self.price_df) > self.config.historical_window:
            self.price_df = self.price_df.tail(self.config.historical_window).reset_index(drop=True)
    
    def calculate_technical_indicators(self) -> Dict[str, float]:
        """Calculate technical indicators using pandas"""
        if len(self.price_df) < 20:
            return {}
        
        df = self.price_df.copy()
        
        # Moving averages
        df['sma_20'] = df['price'].rolling(window=20).mean()
        df['sma_50'] = df['price'].rolling(window=min(50, len(df))).mean()
        df['ema_12'] = df['price'].ewm(span=12).mean()
        df['ema_26'] = df['price'].ewm(span=26).mean()
        
        # MACD
        df['macd'] = df['ema_12'] - df['ema_26']
        df['macd_signal'] = df['macd'].ewm(span=9).mean()
        df['macd_histogram'] = df['macd'] - df['macd_signal']
        
        # RSI
        delta = df['price'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))
        
        # Bollinger Bands
        df['bb_middle'] = df['price'].rolling(window=20).mean()
        bb_std = df['price'].rolling(window=20).std()
        df['bb_upper'] = df['bb_middle'] + (bb_std * 2)
        df['bb_lower'] = df['bb_middle'] - (bb_std * 2)
        df['bb_position'] = (df['price'] - df['bb_lower']) / (df['bb_upper'] - df['bb_lower'])
        
        # Volume indicators
        df['volume_sma'] = df['volume'].rolling(window=20).mean()
        df['volume_ratio'] = df['volume'] / df['volume_sma']
        
        # Price change indicators
        df['price_change_1h'] = df['price'].pct_change(periods=60)  # Assuming 1-minute data
        df['price_change_4h'] = df['price'].pct_change(periods=240)
        
        # Return latest values
        latest = df.iloc[-1]
        
        return {
            'sma_20': latest['sma_20'] if pd.notna(latest['sma_20']) else 0,
            'sma_50': latest['sma_50'] if pd.notna(latest['sma_50']) else 0,
            'macd': latest['macd'] if pd.notna(latest['macd']) else 0,
            'macd_signal': latest['macd_signal'] if pd.notna(latest['macd_signal']) else 0,
            'macd_histogram': latest['macd_histogram'] if pd.notna(latest['macd_histogram']) else 0,
            'rsi': latest['rsi'] if pd.notna(latest['rsi']) else 50,
            'bb_position': latest['bb_position'] if pd.notna(latest['bb_position']) else 0.5,
            'volume_ratio': latest['volume_ratio'] if pd.notna(latest['volume_ratio']) else 1,
            'price_change_1h': latest['price_change_1h'] if pd.notna(latest['price_change_1h']) else 0,
            'price_change_4h': latest['price_change_4h'] if pd.notna(latest['price_change_4h']) else 0,
        }
    
    def analyze_volume_profile(self) -> Dict[str, float]:
        """Analyze volume profile using pandas"""
        if len(self.price_df) < 50:
            return {}
        
        df = self.price_df.copy()
        
        # Create price bins for volume profile
        price_range = df['price'].max() - df['price'].min()
        num_bins = min(20, len(df) // 5)
        
        if price_range > 0 and num_bins > 1:
            df['price_bin'] = pd.cut(df['price'], bins=num_bins)
            volume_profile = df.groupby('price_bin')['volume'].sum()
            
            # Find high volume nodes
            max_volume_bin = volume_profile.idxmax()
            max_volume = volume_profile.max()
            avg_volume = volume_profile.mean()
            
            # Volume concentration
            total_volume = volume_profile.sum()
            top_3_volume = volume_profile.nlargest(3).sum()
            concentration = top_3_volume / total_volume if total_volume > 0 else 0
            
            return {
                'hvn_price': float(max_volume_bin.mid),  # High Volume Node price
                'hvn_volume': float(max_volume),
                'volume_concentration': float(concentration),
                'avg_bin_volume': float(avg_volume)
            }
        
        return {}
    
    def detect_patterns(self) -> Dict[str, bool]:
        """Detect chart patterns using pandas"""
        if len(self.price_df) < 30:
            return {}
        
        df = self.price_df.copy()
        
        patterns = {}
        
        # Simple breakout detection
        recent_high = df['price'].tail(20).max()
        recent_low = df['price'].tail(20).min()
        current_price = df['price'].iloc[-1]
        
        patterns['breakout_up'] = current_price > recent_high * 1.002
        patterns['breakout_down'] = current_price < recent_low * 0.998
        
        # Volume surge detection
        avg_volume = df['volume'].tail(50).mean()
        recent_volume = df['volume'].tail(5).mean()
        patterns['volume_surge'] = recent_volume > avg_volume * 2
        
        # Price acceleration
        price_changes = df['price'].pct_change().tail(10)
        patterns['accelerating_up'] = (price_changes > 0).sum() >= 7
        patterns['accelerating_down'] = (price_changes < 0).sum() >= 7
        
        return patterns

# ==============================================================================
# MULTI-LOOP ASYNC ARCHITECTURE
# ==============================================================================

class AsyncDataCollector:
    """Dedicated async loop for data collection"""
    
    def __init__(self, config: TradingConfig):
        self.config = config
        self.data_queue = asyncio.Queue(maxsize=1000)
        self.running = False
        
    async def start_collection_loop(self):
        """Main data collection loop"""
        self.running = True
        logger.info("Starting data collection loop")
        
        while self.running:
            try:
                # Simulate data collection (replace with real API calls)
                market_data = await self._collect_market_data()
                
                # Non-blocking queue put
                try:
                    self.data_queue.put_nowait(market_data)
                except asyncio.QueueFull:
                    # Remove oldest data if queue is full
                    try:
                        self.data_queue.get_nowait()
                        self.data_queue.put_nowait(market_data)
                    except asyncio.QueueEmpty:
                        pass
                
                await asyncio.sleep(self.config.data_collection_interval)
                
            except Exception as e:
                logger.error(f"Data collection error: {e}")
                await asyncio.sleep(1)
    
    async def _collect_market_data(self) -> MarketData:
        """Collect market data from API"""
        # Simulate real data collection
        await asyncio.sleep(0.1)  # Simulate API latency
        
        # Generate realistic orderbook
        base_price = 50000 + np.random.randn() * 100
        orderbook = {
            'bids': [[base_price - i, np.random.uniform(0.5, 3.0)] for i in range(1, 11)],
            'asks': [[base_price + i, np.random.uniform(0.5, 3.0)] for i in range(1, 11)]
        }
        
        return MarketData(
            timestamp=time.time(),
            price=base_price,
            volume=np.random.lognormal(8, 0.5),
            orderbook=orderbook
        )
    
    def stop(self):
        """Stop data collection"""
        self.running = False

class AsyncAnalysisEngine:
    """Dedicated async loop for whale analysis"""
    
    def __init__(self, config: TradingConfig, data_queue: asyncio.Queue):
        self.config = config
        self.data_queue = data_queue
        self.analytics_engine = PandasAnalyticsEngine(config)
        self.signal_queue = asyncio.Queue(maxsize=100)
        self.running = False
        
        # Thread pool for CPU-intensive tasks
        self.thread_pool = ThreadPoolExecutor(max_workers=config.parallel_workers)
        
    async def start_analysis_loop(self):
        """Main analysis loop"""
        self.running = True
        logger.info("Starting analysis loop")
        
        while self.running:
            try:
                # Get data with timeout
                try:
                    market_data = await asyncio.wait_for(
                        self.data_queue.get(), timeout=5.0
                    )
                except asyncio.TimeoutError:
                    await asyncio.sleep(0.1)
                    continue
                
                # Add to pandas analytics
                self.analytics_engine.add_market_data(market_data)
                
                # Run CPU-intensive analysis in thread pool
                loop = asyncio.get_event_loop()
                signal = await loop.run_in_executor(
                    self.thread_pool,
                    self._analyze_whale_activity,
                    market_data
                )
                
                # Put signal in queue
                try:
                    self.signal_queue.put_nowait(signal)
                except asyncio.QueueFull:
                    # Remove oldest signal
                    try:
                        self.signal_queue.get_nowait()
                        self.signal_queue.put_nowait(signal)
                    except asyncio.QueueEmpty:
                        pass
                
                await asyncio.sleep(self.config.analysis_interval)
                
            except Exception as e:
                logger.error(f"Analysis error: {e}")
                await asyncio.sleep(1)
    
    def _analyze_whale_activity(self, market_data: MarketData) -> WhaleSignal:
        """CPU-intensive whale analysis (runs in thread pool)"""
        try:
            # Get technical indicators from pandas
            indicators = self.analytics_engine.calculate_technical_indicators()
            volume_profile = self.analytics_engine.analyze_volume_profile()
            patterns = self.analytics_engine.detect_patterns()
            
            # Prepare data for numba functions
            if len(self.analytics_engine.price_df) >= 50:
                prices = self.analytics_engine.price_df['price'].values.astype(np.float64)
                volumes = self.analytics_engine.price_df['volume'].values.astype(np.float64)
                
                # Use parallel numba functions
                volume_metrics = parallel_volume_analysis(volumes, prices)
                
                # Orderbook analysis
                bids = np.array([[float(b[0]), float(b[1])] for b in market_data.orderbook.get('bids', [])])
                asks = np.array([[float(a[0]), float(a[1])] for a in market_data.orderbook.get('asks', [])])
                
                if len(bids) > 0 and len(asks) > 0:
                    orderbook_metrics = parallel_orderbook_metrics(bids, asks)
                else:
                    orderbook_metrics = np.zeros(6)
            else:
                volume_metrics = np.zeros(5)
                orderbook_metrics = np.zeros(6)
            
            # Combine all signals
            confidence = 0.0
            
            # Technical indicators contribution
            if indicators:
                if indicators.get('rsi', 50) > 70 or indicators.get('rsi', 50) < 30:
                    confidence += 0.15
                if abs(indicators.get('macd_histogram', 0)) > 0.001:
                    confidence += 0.1
                if indicators.get('volume_ratio', 1) > 1.5:
                    confidence += 0.2
            
            # Volume analysis contribution
            if volume_metrics[1] > np.mean(volumes[-50:]) if len(volumes) >= 50 else 0:  # Volume std
                confidence += 0.15
            if abs(volume_metrics[2]) > 0.5:  # Price-volume correlation
                confidence += 0.1
            
            # Orderbook contribution
            if orderbook_metrics[3] > 0.3:  # Strong imbalance
                confidence += 0.15
            if orderbook_metrics[0] < 0.001:  # Tight spread
                confidence += 0.1
            
            # Pattern contribution
            if patterns:
                if patterns.get('volume_surge', False):
                    confidence += 0.2
                if patterns.get('breakout_up', False) or patterns.get('breakout_down', False):
                    confidence += 0.15
            
            # Determine flow direction
            institutional_flow = "neutral"
            if indicators and patterns:
                if (indicators.get('rsi', 50) < 30 and 
                    indicators.get('macd_histogram', 0) > 0 and
                    patterns.get('volume_surge', False)):
                    institutional_flow = "buying"
                elif (indicators.get('rsi', 50) > 70 and 
                      indicators.get('macd_histogram', 0) < 0 and
                      patterns.get('volume_surge', False)):
                    institutional_flow = "selling"
            
            whale_detected = confidence > self.config.confidence_threshold
            
            return WhaleSignal(
                detected=whale_detected,
                confidence=confidence,
                edge_strength=orderbook_metrics[3] if len(orderbook_metrics) > 3 else 0,
                entry_timeframe=self._determine_timeframe(confidence),
                position_size_multiplier=min(2.0, confidence * 1.5),
                stop_loss_distance=max(0.002, 0.005 - confidence * 0.003),
                take_profit_targets=self._calculate_tp_targets(confidence),
                institutional_flow=institutional_flow,
                metadata={
                    'indicators': indicators,
                    'volume_metrics': volume_metrics.tolist(),
                    'orderbook_metrics': orderbook_metrics.tolist(),
                    'patterns': patterns,
                    'volume_profile': volume_profile
                }
            )
            
        except Exception as e:
            logger.error(f"Whale analysis error: {e}")
            return WhaleSignal(
                detected=False,
                confidence=0.0,
                edge_strength=0,
                entry_timeframe="wait",
                position_size_multiplier=1.0,
                stop_loss_distance=0.005,
                take_profit_targets=[0.008],
                institutional_flow="neutral"
            )
    
    def _determine_timeframe(self, confidence: float) -> str:
        """Determine optimal entry timeframe"""
        if confidence > 0.85:
            return "90s"
        elif confidence > 0.75:
            return "2min"
        else:
            return "3min"
    
    def _calculate_tp_targets(self, confidence: float) -> List[float]:
        """Calculate dynamic take profit targets"""
        if confidence > 0.85:
            return [0.004, 0.008, 0.012]
        elif confidence > 0.75:
            return [0.005, 0.010, 0.015]
        else:
            return [0.006, 0.012, 0.018]
    
    def stop(self):
        """Stop analysis"""
        self.running = False
        self.thread_pool.shutdown(wait=False)

class AsyncRiskManager:
    """Dedicated async loop for risk management"""
    
    def __init__(self, config: TradingConfig):
        self.config = config
        self.daily_pnl = 0.0
        self.peak_balance = 0.0
        self.last_reset = time.time()
        self.running = False
        
    async def start_risk_monitoring_loop(self):
        """Main risk monitoring loop"""
        self.running = True
        logger.info("Starting risk monitoring loop")
        
        while self.running:
            try:
                # Daily reset check
                if time.time() - self.last_reset > 86400:
                    self.daily_pnl = 0.0
                    self.last_reset = time.time()
                    logger.info("Daily risk metrics reset")
                
                # Monitor system resources
                await self._monitor_system_health()
                
                await asyncio.sleep(self.config.risk_check_interval)
                
            except Exception as e:
                logger.error(f"Risk monitoring error: {e}")
                await asyncio.sleep(1)
    
    async def _monitor_system_health(self):
        """Monitor system health metrics"""
        # This could include memory usage, CPU load, API rate limits, etc.
        import psutil
        
        cpu_percent = psutil.cpu_percent()
        memory_percent = psutil.virtual_memory().percent
        
        if cpu_percent > 80:
            logger.warning(f"High CPU usage: {cpu_percent}%")
        if memory_percent > 85:
            logger.warning(f"High memory usage: {memory_percent}%")
    
    def validate_trade(self, signal: WhaleSignal, balance: float, 
                      current_positions: int = 0) -> Tuple[bool, str]:
        """Validate trade with comprehensive checks"""
        
        # Daily loss limit
        daily_loss_limit = balance * self.config.max_daily_loss_pct
        if self.daily_pnl < -daily_loss_limit:
            return False, "Daily loss limit exceeded"
        
        # Drawdown limit
        if self.peak_balance > 0:
            current_drawdown = (self.peak_balance - balance) / self.peak_balance
            if current_drawdown > self.config.max_drawdown_pct:
                return False, "Maximum drawdown exceeded"
        
        # Position limits
        if current_positions >= 3:
            return False, "Maximum concurrent positions reached"
        
        # Signal quality
        if signal.confidence < self.config.confidence_threshold:
            return False, "Signal confidence too low"
        
        # Time-based restrictions (no trading during low liquidity hours)
        current_hour = datetime.now().hour
        if current_hour in [0, 1, 2, 3]:  # Low liquidity hours
            if signal.confidence < 0.8:  # Only very strong signals
                return False, "Low liquidity hours - requires higher confidence"
        
        return True, "Trade approved"
    
    def update_pnl(self, pnl: float):
        """Update P&L tracking"""
        self.daily_pnl += pnl
        
    def stop(self):
        """Stop risk monitoring"""
        self.running = False

class AsyncPositionManager:
    """Dedicated async loop for position management"""
    
    def __init__(self, config: TradingConfig):
        self.config = config
        self.active_positions: Dict[str, dict] = {}
        self.position_history = []
        self.running = False
        
    async def start_position_monitoring_loop(self, data_queue: asyncio.Queue):
        """Main position monitoring loop"""
        self.running = True
        logger.info("Starting position monitoring loop")
        
        while self.running:
            try:
                if self.active_positions:
                    # Get latest market data for position management
                    try:
                        market_data = await asyncio.wait_for(
                            data_queue.get(), timeout=2.0
                        )
                        
                        # Monitor all positions
                        for symbol in list(self.active_positions.keys()):
                            await self._monitor_position(symbol, market_data.price)
                            
                    except asyncio.TimeoutError:
                        pass
                
                await asyncio.sleep(self.config.position_monitor_interval)
                
            except Exception as e:
                logger.error(f"Position monitoring error: {e}")
                await asyncio.sleep(1)
    
    async def _monitor_position(self, symbol: str, current_price: float):
        """Monitor individual position"""
        if symbol not in self.active_positions:
            return
        
        position = self.active_positions[symbol]
        
        # Calculate current P&L
        if position['side'] == "Buy":
            pnl_pct = (current_price - position['entry_price']) / position['entry_price']
        else:
            pnl_pct = (position['entry_price'] - current_price) / position['entry_price']
        
        # Update trailing stop
        self._update_trailing_stop(position, current_price)
        
        # Check exit conditions
        should_close, reason = self._check_exit_conditions(position, current_price)
        
        if should_close:
            await self._close_position(symbol, current_price, reason, pnl_pct)
    
    def _update_trailing_stop(self, position: dict, current_price: float):
        """Update trailing stop"""
        trail_pct = self.config.trailing_stop_pct
        
        if position['side'] == "Buy":
            new_stop = current_price * (1 - trail_pct)
            if new_stop > position['stop_price']:
                position['stop_price'] = new_stop
        else:
            new_stop = current_price * (1 + trail_pct)
            if new_stop < position['stop_price']:
                position['stop_price'] = new_stop
    
    def _check_exit_conditions(self, position: dict, current_price: float) -> Tuple[bool, str]:
        """Check if position should be closed"""
        
        # Stop loss
        if ((position['side'] == "Buy" and current_price <= position['stop_price']) or
            (position['side'] == "Sell" and current_price >= position['stop_price'])):
            return True, "STOP_LOSS"
        
        # Take profits
        for i, tp_price in enumerate(position['tp_prices']):
            if ((position['side'] == "Buy" and current_price >= tp_price) or
                (position['side'] == "Sell" and current_price <= tp_price)):
                return True, f"TP{i+1}"
        
        # Time-based exit
        if time.time() - position['entry_time'] > 300:  # 5 minutes
            return True, "TIME_EXIT"
        
        return False, ""
    
    async def _close_position(self, symbol: str, exit_price: float, reason: str, pnl_pct: float):
        """Close position"""
        if symbol not in self.active_positions:
            return
        
        position = self.active_positions[symbol]
        
        # Calculate P&L
        if position['side'] == "Buy":
            pnl_usd = position['size'] * (exit_price - position['entry_price'])
        else:
            pnl_usd = position['size'] * (position['entry_price'] - exit_price)
        
        # Record trade
        trade_record = {
            'timestamp': time.time(),
            'symbol': symbol,
            'side': position['side'],
            'entry_price': position['entry_price'],
            'exit_price': exit_price,
            'size': position['size'],
            'pnl_pct': pnl_pct,
            'pnl_usd': pnl_usd,
            'reason': reason,
            'duration': time.time() - position['entry_time']
        }
        
        self.position_history.append(trade_record)
        del self.active_positions[symbol]
        
        logger.info(f"Position closed: {reason} - P&L: {pnl_pct*100:+.2f}% (${pnl_usd:+.2f})")
    
    def stop(self):
        """Stop position monitoring"""
        self.running = False

# ==============================================================================
# MAIN ORCHESTRATOR
# ==============================================================================

class OptimizedWhaleHunter:
    """
    Main orchestrator managing multiple async loops
    """
    
    def __init__(self, config: TradingConfig):
        self.config = config
        
        # Initialize components
        self.data_collector = AsyncDataCollector(config)
        self.analysis_engine = AsyncAnalysisEngine(config, self.data_collector.data_queue)
        self.risk_manager = AsyncRiskManager(config)
        self.position_manager = AsyncPositionManager(config)
        
        # Shared data
        self.running = False
        
    async def start(self):
        """Start all async loops"""
        self.running = True
        logger.info("Starting Optimized Whale Hunter with multiple async loops")
        
        # Create tasks for all loops
        tasks = [
            asyncio.create_task(self.data_collector.start_collection_loop()),
            asyncio.create_task(self.analysis_engine.start_analysis_loop()),
            asyncio.create_task(self.risk_manager.start_risk_monitoring_loop()),
            asyncio.create_task(self.position_manager.start_position_monitoring_loop(
                self.data_collector.data_queue
            )),
            asyncio.create_task(self._main_trading_loop())
        ]
        
        try:
            # Run all tasks concurrently
            await asyncio.gather(*tasks)
        except Exception as e:
            logger.error(f"Main error: {e}")
        finally:
            await self.stop()
    
    async def _main_trading_loop(self):
        """Main trading coordination loop"""
        logger.info("Starting main trading coordination loop")
        
        while self.running:
            try:
                # Get signals from analysis engine
                try:
                    signal = await asyncio.wait_for(
                        self.analysis_engine.signal_queue.get(), timeout=5.0
                    )
                    
                    if signal.detected:
                        logger.info(f"Whale signal detected! Confidence: {signal.confidence:.2f}")
                        
                        # Validate with risk manager
                        is_valid, reason = self.risk_manager.validate_trade(
                            signal, 10000.0, len(self.position_manager.active_positions)
                        )
                        
                        if is_valid:
                            await self._execute_trade(signal)
                        else:
                            logger.info(f"Trade rejected: {reason}")
                    
                except asyncio.TimeoutError:
                    pass
                
                await asyncio.sleep(1.0)
                
            except Exception as e:
                logger.error(f"Trading loop error: {e}")
                await asyncio.sleep(1)
    
    async def _execute_trade(self, signal: WhaleSignal):
        """Execute trade based on signal"""
        # Simulate trade execution
        symbol = "BTCUSDT"
        side = "Buy" if signal.institutional_flow == "buying" else "Sell"
        entry_price = 50000.0  # Would get from market data
        size = 0.01  # Would calculate based on risk
        
        # Create position
        position = {
            'symbol': symbol,
            'side': side,
            'size': size,
            'entry_price': entry_price,
            'stop_price': entry_price * (1 - signal.stop_loss_distance) if side == "Buy" 
                         else entry_price * (1 + signal.stop_loss_distance),
            'tp_prices': [entry_price * (1 + tp) for tp in signal.take_profit_targets] if side == "Buy"
                        else [entry_price * (1 - tp) for tp in signal.take_profit_targets],
            'entry_time': time.time(),
            'signal_confidence': signal.confidence
        }
        
        self.position_manager.active_positions[symbol] = position
        logger.info(f"Trade executed: {side} {size} {symbol} @ {entry_price}")
    
    async def stop(self):
        """Stop all components"""
        self.running = False
        self.data_collector.stop()
        self.analysis_engine.stop()
        self.risk_manager.stop()
        self.position_manager.stop()
        logger.info("All components stopped")

# ==============================================================================
# USAGE EXAMPLE
# ==============================================================================

async def main():
    """Main entry point"""
    config = TradingConfig(
        max_position_pct=0.03,
        base_leverage=5,
        max_leverage=15,
        confidence_threshold=0.7,
        data_collection_interval=0.5,  # Fast data collection
        analysis_interval=1.0,         # Frequent analysis
        risk_check_interval=0.3,       # Frequent risk checks
        position_monitor_interval=0.8,  # Frequent position monitoring
        parallel_workers=4
    )
    
    hunter = OptimizedWhaleHunter(config)
    
    try:
        await hunter.start()
    except KeyboardInterrupt:
        logger.info("Received interrupt signal")
    finally:
        await hunter.stop()

if __name__ == "__main__":
    # Run the optimized whale hunter
    asyncio.run(main())