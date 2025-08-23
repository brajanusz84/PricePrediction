"""
WHALE HUNTER - Micro Bot 2-3min Scalper
=====================================
Combines:
- Cross-exchange latency arbitrage (quantum_edge)
- Orderbook DNA mutation detection  
- Institutional flow pattern recognition
- Adaptive entropy-based position sizing
- Multi-timeframe confluence validation

TARGET: 0.3-0.8% per trade, 60%+ win rate
TIMEFRAME: 2-3 minutes (sweet spot)
CAPITAL EFFICIENCY: High leverage with tight stops
"""

import asyncio
import time
import numpy as np
import pandas as pd
from collections import deque
from typing import Dict, Optional, Tuple, List
from dataclasses import dataclass
from numba import njit, prange
import hashlib
import logging
from bybit_v5_rocket_plus import BybitRocket

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ==============================================================================
# CORE NUMBA-OPTIMIZED FUNCTIONS
# ==============================================================================

@njit(cache=True, fastmath=True)
def quantum_edge(book_bybit: np.ndarray, book_binance: np.ndarray, latency_ms: float) -> int:
    """
    Ultra-fast cross-exchange edge detection
    book format: [bid_price, ask_price, bid_vol, ask_vol]
    Returns: 1=long, -1=short, 0=no edge
    """
    # Micro-structure analysis
    mid_bybit = (book_bybit[0] + book_bybit[1]) / 2
    mid_binance = (book_binance[0] + book_binance[1]) / 2
    
    # Orderbook slopes (liquidity depth indicator)
    bid_slope_bb = book_bybit[2] / (book_bybit[0] + 1e-8)
    ask_slope_bb = book_bybit[3] / (book_bybit[1] + 1e-8)
    bid_slope_bn = book_binance[2] / (book_binance[0] + 1e-8)
    ask_slope_bn = book_binance[3] / (book_binance[1] + 1e-8)
    
    # Imbalance flux
    imb_bybit = (book_bybit[2] - book_bybit[3]) / (book_bybit[2] + book_bybit[3] + 1e-8)
    imb_binance = (book_binance[2] - book_binance[3]) / (book_binance[2] + book_binance[3] + 1e-8)
    flux = imb_bybit - imb_binance
    
    # Fair value delta
    fair_delta = (mid_bybit - mid_binance) / mid_bybit
    
    # Slope divergence (institutional pressure)
    slope_div = (bid_slope_bb - bid_slope_bn) - (ask_slope_bb - ask_slope_bn)
    
    # Latency-adjusted edge calculation
    EDGE_FEE = 0.0006  # 0.06% total fees
    EDGE_SLIP = 0.0001  # Slippage estimate
    latency_penalty = latency_ms * 1e-6  # Convert to proportion
    
    net_edge = fair_delta + 0.4 * flux + 0.3 * slope_div - EDGE_FEE - EDGE_SLIP - latency_penalty
    
    # Edge thresholds (tuned for 2-3min holds)
    if net_edge > 0.0012:  # 0.12% minimum edge
        return 1
    elif net_edge < -0.0012:
        return -1
    else:
        return 0

@njit(cache=True, fastmath=True)
def whale_volume_signature(volumes: np.ndarray, window: int = 20) -> float:
    """
    Detect institutional volume patterns
    Returns score 0-1 (higher = more institutional)
    """
    if len(volumes) < window:
        return 0.0
    
    recent_vol = volumes[-window:]
    
    # Volume clustering (whales trade in similar sizes)
    vol_std = np.std(recent_vol)
    vol_mean = np.mean(recent_vol)
    cv = vol_std / (vol_mean + 1e-8)  # Coefficient of variation
    
    # Spike detection
    last_vol = volumes[-1]
    vol_z_score = (last_vol - vol_mean) / (vol_std + 1e-8)
    
    # Persistence (institutional orders take time)
    persistence = 0.0
    if len(volumes) >= 5:
        recent_5 = volumes[-5:]
        above_avg = np.sum(recent_5 > vol_mean) / 5.0
        persistence = above_avg
    
    # Composite whale score
    cluster_score = max(0, 1.0 - cv / 2.0)  # Lower CV = more institutional
    spike_score = min(1.0, max(0, vol_z_score / 3.0))  # Normalize spike
    
    whale_score = 0.4 * cluster_score + 0.4 * spike_score + 0.2 * persistence
    return min(1.0, whale_score)

@njit(cache=True, fastmath=True)
def entropy_momentum_signal(prices: np.ndarray, volumes: np.ndarray) -> float:
    """
    Entropy-based momentum detection
    Returns signal strength -1 to +1
    """
    if len(prices) < 20:
        return 0.0
    
    # Price entropy (market efficiency measure)
    price_changes = np.diff(prices)
    pos_changes = price_changes[price_changes > 0]
    neg_changes = price_changes[price_changes < 0]
    
    if len(pos_changes) == 0 or len(neg_changes) == 0:
        return 0.0
    
    # Simple entropy approximation
    pos_ratio = len(pos_changes) / len(price_changes)
    neg_ratio = len(neg_changes) / len(price_changes)
    entropy = -(pos_ratio * np.log2(pos_ratio + 1e-8) + neg_ratio * np.log2(neg_ratio + 1e-8))
    
    # Momentum calculation
    momentum = (prices[-1] - prices[-10]) / prices[-10]
    vol_momentum = (volumes[-5:].mean() - volumes[-20:-5].mean()) / volumes[-20:-5].mean()
    
    # Signal strength (low entropy + strong momentum = strong signal)
    entropy_factor = max(0, 1.0 - entropy)  # Lower entropy = more directional
    momentum_factor = np.tanh(momentum * 100)  # Normalize momentum
    volume_factor = np.tanh(vol_momentum)
    
    signal = momentum_factor * (0.6 * entropy_factor + 0.4 * volume_factor)
    return np.clip(signal, -1.0, 1.0)

# ==============================================================================
# ORDERBOOK DNA SYSTEM
# ==============================================================================

class OrderbookDNA:
    """Advanced orderbook fingerprinting for institutional detection"""
    
    @staticmethod
    def generate_dna(orderbook: Dict, levels: int = 10) -> str:
        """Generate unique DNA fingerprint of orderbook structure"""
        try:
            bids = orderbook.get('bids', [])[:levels]
            asks = orderbook.get('asks', [])[:levels]
            
            # Price level clustering
            bid_prices = [round(float(b[0]) / 10) * 10 for b in bids]  # Round to $10
            ask_prices = [round(float(a[0]) / 10) * 10 for a in asks]
            
            # Volume distribution pattern
            bid_vols = [min(999, round(float(b[1]) * 100)) for b in bids]  # Normalize volumes
            ask_vols = [min(999, round(float(a[1]) * 100)) for a in asks]
            
            # Create DNA sequence
            dna_components = bid_prices + ask_prices + bid_vols + ask_vols
            dna_string = ''.join(map(str, dna_components))
            
            # Hash to fixed length
            return hashlib.md5(dna_string.encode()).hexdigest()[:16]
            
        except Exception:
            return "0000000000000000"  # Fallback DNA
    
    @staticmethod
    def calculate_mutation_rate(dna1: str, dna2: str) -> float:
        """Calculate genetic distance between orderbook states"""
        if len(dna1) != len(dna2):
            return 1.0
        
        mutations = sum(c1 != c2 for c1, c2 in zip(dna1, dna2))
        return mutations / len(dna1)
    
    @staticmethod
    def detect_institutional_pattern(mutation_history: List[float], threshold: float = 0.4) -> bool:
        """
        Detect institutional trading patterns via DNA mutation analysis
        Institutions cause sudden, large mutations followed by stability
        """
        if len(mutation_history) < 5:
            return False
        
        recent_mutations = mutation_history[-5:]
        
        # Pattern: High mutation followed by low mutations (whale -> absorption)
        spike_detected = any(m > threshold for m in recent_mutations[-2:])
        stabilization = all(m < threshold * 0.5 for m in recent_mutations[-3:-1])
        
        return spike_detected and stabilization

# ==============================================================================
# MAIN WHALE HUNTER BOT CLASS
# ==============================================================================

@dataclass
class WhaleSignal:
    """Data structure for whale detection results"""
    detected: bool
    confidence: float
    edge_strength: float
    entry_timeframe: str
    position_size_multiplier: float
    stop_loss_distance: float
    take_profit_targets: List[float]
    institutional_flow: str  # "buying", "selling", "neutral"

class WhaleHunterBot:
    """
    Advanced 2-3 minute scalping bot with institutional detection
    """
    
    def __init__(self, 
                 api_key: str, 
                 secret: str, 
                 testnet: bool = True,
                 base_capital: float = 1000.0):
        
        # API connection
        self.bybit = BybitRocket(api_key, secret, testnet=testnet)
        
        # Configuration
        self.base_capital = base_capital
        self.max_position_pct = 0.05  # 5% max position size
        self.base_leverage = 10
        self.max_leverage = 25
        
        # Data storage
        self.price_history = deque(maxlen=100)
        self.volume_history = deque(maxlen=100)
        self.orderbook_dna_history = deque(maxlen=50)
        self.mutation_history = deque(maxlen=20)
        self.trade_history = []
        
        # State tracking
        self.last_orderbook_dna = None
        self.active_position = None
        self.last_trade_time = 0
        self.daily_pnl = 0.0
        self.trade_count = 0
        
        # Performance metrics
        self.win_rate = 0.0
        self.avg_win = 0.0
        self.avg_loss = 0.0
        
    async def initialize(self):
        """Initialize bot and validate connection"""
        if not await self.bybit.health():
            raise Exception("Bybit API connection failed")
        
        balance = await self.bybit.balance()
        logger.info(f"Bot initialized - Balance: ${balance:.2f} USDT")
        
        # Pre-warm data structures
        await self._collect_initial_data()
    
    async def _collect_initial_data(self):
        """Collect initial market data for analysis"""
        logger.info("Collecting initial market data...")
        
        # Get recent klines for warmup
        try:
            # This would need to be implemented in BybitRocket
            # For now, we'll simulate
            for i in range(50):
                price = 50000 + np.random.randn() * 200
                volume = 1000 + np.random.randn() * 100
                self.price_history.append(price)
                self.volume_history.append(volume)
                await asyncio.sleep(0.01)  # Prevent overwhelming
                
        except Exception as e:
            logger.warning(f"Initial data collection failed: {e}")
    
    async def get_cross_exchange_data(self, symbol: str = "BTCUSDT") -> Tuple[np.ndarray, np.ndarray, float]:
        """
        Get orderbook data from multiple exchanges
        Returns: (bybit_book, binance_book, latency_ms)
        """
        start_time = time.time()
        
        # Get Bybit data
        try:
            bybit_ob = await self.bybit._req(
                "GET", "/v5/market/orderbook", 
                {"category": "linear", "symbol": symbol, "limit": 5}
            )
            
            if not bybit_ob or 'result' not in bybit_ob:
                return None, None, 999.0
                
            bybit_book = np.array([
                float(bybit_ob['result']['b'][0][0]),  # bid price
                float(bybit_ob['result']['a'][0][0]),  # ask price  
                float(bybit_ob['result']['b'][0][1]),  # bid vol
                float(bybit_ob['result']['a'][0][1])   # ask vol
            ])
            
        except Exception as e:
            logger.error(f"Bybit orderbook fetch failed: {e}")
            return None, None, 999.0
        
        # Simulate Binance data (in production, use real Binance API)
        binance_book = bybit_book.copy()
        binance_book[0] -= np.random.rand() * 2  # Slight price difference
        binance_book[1] -= np.random.rand() * 2
        
        latency_ms = (time.time() - start_time) * 1000
        return bybit_book, binance_book, latency_ms
    
    async def detect_whale_activity(self, orderbook: Dict) -> WhaleSignal:
        """
        Main whale detection algorithm combining all signals
        """
        
        # Generate orderbook DNA
        current_dna = OrderbookDNA.generate_dna(orderbook)
        
        # Calculate mutation if we have previous DNA
        mutation_rate = 0.0
        if self.last_orderbook_dna:
            mutation_rate = OrderbookDNA.calculate_mutation_rate(
                self.last_orderbook_dna, current_dna
            )
            self.mutation_history.append(mutation_rate)
        
        self.last_orderbook_dna = current_dna
        self.orderbook_dna_history.append(current_dna)
        
        # Institutional pattern detection
        institutional_detected = OrderbookDNA.detect_institutional_pattern(
            list(self.mutation_history)
        )
        
        # Volume signature analysis
        whale_vol_score = 0.0
        if len(self.volume_history) >= 20:
            volumes = np.array(list(self.volume_history), dtype=np.float64)
            whale_vol_score = whale_volume_signature(volumes)
        
        # Entropy momentum signal
        entropy_signal = 0.0
        if len(self.price_history) >= 20:
            prices = np.array(list(self.price_history), dtype=np.float64)
            volumes = np.array(list(self.volume_history), dtype=np.float64)
            entropy_signal = entropy_momentum_signal(prices, volumes)
        
        # Cross-exchange edge detection
        edge_strength = 0
        bybit_book, binance_book, latency = await self.get_cross_exchange_data()
        if bybit_book is not None and binance_book is not None:
            edge_strength = quantum_edge(bybit_book, binance_book, latency)
        
        # Combine all signals
        base_confidence = 0.0
        
        # DNA mutation confidence
        if mutation_rate > 0.3:
            base_confidence += 0.25
        
        # Institutional pattern confidence
        if institutional_detected:
            base_confidence += 0.30
        
        # Volume whale signature confidence  
        base_confidence += whale_vol_score * 0.25
        
        # Entropy signal confidence
        base_confidence += abs(entropy_signal) * 0.20
        
        # Edge strength boost
        if abs(edge_strength) > 0:
            base_confidence *= 1.5
        
        # Determine entry parameters
        whale_detected = base_confidence > 0.6
        
        if whale_detected:
            # Determine institutional flow direction
            if entropy_signal > 0.3 or edge_strength > 0:
                institutional_flow = "buying"
            elif entropy_signal < -0.3 or edge_strength < 0:
                institutional_flow = "selling"
            else:
                institutional_flow = "neutral"
            
            # Position sizing based on confidence
            size_multiplier = min(2.0, base_confidence * 1.5)
            
            # Dynamic timeframe selection
            if base_confidence > 0.85:
                entry_timeframe = "90s"  # Very fast entry
                stop_distance = 0.002   # 0.2% stop
                tp_targets = [0.004, 0.008, 0.012]  # 0.4%, 0.8%, 1.2%
            elif base_confidence > 0.75:
                entry_timeframe = "2min"
                stop_distance = 0.003   # 0.3% stop
                tp_targets = [0.005, 0.010, 0.015]  # 0.5%, 1.0%, 1.5%
            else:
                entry_timeframe = "3min"
                stop_distance = 0.004   # 0.4% stop  
                tp_targets = [0.006, 0.012, 0.018]  # 0.6%, 1.2%, 1.8%
        else:
            institutional_flow = "neutral"
            size_multiplier = 1.0
            entry_timeframe = "wait"
            stop_distance = 0.005
            tp_targets = [0.008]
        
        return WhaleSignal(
            detected=whale_detected,
            confidence=base_confidence,
            edge_strength=edge_strength,
            entry_timeframe=entry_timeframe,
            position_size_multiplier=size_multiplier,
            stop_loss_distance=stop_distance,
            take_profit_targets=tp_targets,
            institutional_flow=institutional_flow
        )
    
    async def execute_whale_hunt(self, signal: WhaleSignal, current_price: float):
        """Execute trading decision based on whale signal"""
        
        # Risk checks
        if time.time() - self.last_trade_time < 60:  # 1 min cooldown
            logger.info("Trade cooldown active, skipping")
            return False
        
        if self.active_position:
            logger.info("Position already active, skipping")  
            return False
        
        # Position sizing
        balance = await self.bybit.balance()
        base_position_size = (balance * self.max_position_pct) / current_price
        position_size = base_position_size * signal.position_size_multiplier
        
        # Leverage calculation
        leverage = min(self.max_leverage, 
                      int(self.base_leverage * signal.confidence))
        
        # Determine trade direction
        if signal.institutional_flow == "buying" or signal.edge_strength > 0:
            side = "Buy"
            stop_price = current_price * (1 - signal.stop_loss_distance)
            tp_prices = [current_price * (1 + tp) for tp in signal.take_profit_targets]
        elif signal.institutional_flow == "selling" or signal.edge_strength < 0:
            side = "Sell"
            stop_price = current_price * (1 + signal.stop_loss_distance)
            tp_prices = [current_price * (1 - tp) for tp in signal.take_profit_targets]
        else:
            logger.info("Neutral signal, no trade direction")
            return False
        
        # Execute trade
        try:
            # Set leverage
            await self.bybit.leverage("BTCUSDT", leverage)
            
            # Place market order
            success = await self.bybit.market_order("BTCUSDT", side, position_size)
            
            if success:
                self.active_position = {
                    'side': side,
                    'size': position_size,
                    'entry_price': current_price,
                    'stop_price': stop_price,
                    'tp_prices': tp_prices,
                    'entry_time': time.time(),
                    'signal_confidence': signal.confidence
                }
                
                self.last_trade_time = time.time()
                
                logger.info(f"WHALE HUNT EXECUTED: {side} {position_size:.6f} BTC @ ${current_price:.2f}")
                logger.info(f"Confidence: {signal.confidence:.2f}, Leverage: {leverage}x")
                logger.info(f"Stop: ${stop_price:.2f}, TP: {tp_prices}")
                
                return True
            else:
                logger.error("Order execution failed")
                return False
                
        except Exception as e:
            logger.error(f"Trade execution error: {e}")
            return False
    
    async def manage_active_position(self):
        """Manage active position with trailing stops and partial profits"""
        if not self.active_position:
            return
        
        current_price = await self.bybit.price("BTCUSDT")
        position = self.active_position
        
        # Calculate current P&L
        if position['side'] == "Buy":
            pnl_pct = (current_price - position['entry_price']) / position['entry_price']
        else:
            pnl_pct = (position['entry_price'] - current_price) / position['entry_price']
        
        # Check stop loss
        if ((position['side'] == "Buy" and current_price <= position['stop_price']) or
            (position['side'] == "Sell" and current_price >= position['stop_price'])):
            
            await self._close_position("STOP_LOSS", current_price, pnl_pct)
            return
        
        # Check take profits
        tp_hit = False
        for i, tp_price in enumerate(position['tp_prices']):
            if ((position['side'] == "Buy" and current_price >= tp_price) or
                (position['side'] == "Sell" and current_price <= tp_price)):
                
                if i == 0:  # First TP - take 50%
                    await self._partial_close(0.5, f"TP1", current_price)
                    tp_hit = True
                elif i == 1:  # Second TP - take 30% of remaining
                    await self._partial_close(0.3, f"TP2", current_price)  
                    tp_hit = True
                elif i == 2:  # Final TP - close all
                    await self._close_position("TP3", current_price, pnl_pct)
                    return
        
        # Trailing stop after first TP
        if tp_hit and len(position['tp_prices']) > 1:
            self._update_trailing_stop(current_price)
        
        # Time-based exit (max 5 minutes)
        if time.time() - position['entry_time'] > 300:
            await self._close_position("TIME_EXIT", current_price, pnl_pct)
    
    async def _close_position(self, reason: str, price: float, pnl_pct: float):
        """Close active position and record trade"""
        position = self.active_position
        
        try:
            # Determine close side
            close_side = "Sell" if position['side'] == "Buy" else "Buy"
            
            # Close position
            success = await self.bybit.market_order("BTCUSDT", close_side, position['size'])
            
            if success:
                # Record trade
                pnl_usd = position['size'] * abs(price - position['entry_price'])
                if pnl_pct < 0:
                    pnl_usd = -pnl_usd
                
                trade_record = {
                    'timestamp': time.time(),
                    'side': position['side'],
                    'entry_price': position['entry_price'],
                    'exit_price': price,
                    'size': position['size'],
                    'pnl_pct': pnl_pct,
                    'pnl_usd': pnl_usd,
                    'reason': reason,
                    'confidence': position['signal_confidence']
                }
                
                self.trade_history.append(trade_record)
                self.daily_pnl += pnl_usd
                self.trade_count += 1
                
                # Update performance metrics
                self._update_performance_metrics()
                
                logger.info(f"POSITION CLOSED: {reason}")
                logger.info(f"P&L: {pnl_pct*100:+.2f}% (${pnl_usd:+.2f})")
                logger.info(f"Daily P&L: ${self.daily_pnl:+.2f}, Win Rate: {self.win_rate:.1f}%")
                
                self.active_position = None
                
        except Exception as e:
            logger.error(f"Position close failed: {e}")
    
    async def _partial_close(self, percentage: float, reason: str, price: float):
        """Partially close position"""
        if not self.active_position:
            return
        
        position = self.active_position
        close_size = position['size'] * percentage
        
        try:
            close_side = "Sell" if position['side'] == "Buy" else "Buy"
            success = await self.bybit.market_order("BTCUSDT", close_side, close_size)
            
            if success:
                # Update position size
                position['size'] -= close_size
                
                # Calculate partial P&L
                if position['side'] == "Buy":
                    pnl_pct = (price - position['entry_price']) / position['entry_price']
                else:
                    pnl_pct = (position['entry_price'] - price) / position['entry_price']
                
                partial_pnl = close_size * abs(price - position['entry_price'])
                if pnl_pct < 0:
                    partial_pnl = -partial_pnl
                
                self.daily_pnl += partial_pnl
                
                logger.info(f"PARTIAL CLOSE: {reason} - {percentage*100}% closed")
                logger.info(f"Partial P&L: ${partial_pnl:+.2f}")
                
        except Exception as e:
            logger.error(f"Partial close failed: {e}")
    
    def _update_trailing_stop(self, current_price: float):
        """Update trailing stop loss"""
        if not self.active_position:
            return
        
        position = self.active_position
        
        if position['side'] == "Buy":
            # Trail stop up
            new_stop = current_price * 0.997  # 0.3% trailing
            if new_stop > position['stop_price']:
                position['stop_price'] = new_stop
        else:
            # Trail stop down  
            new_stop = current_price * 1.003  # 0.3% trailing
            if new_stop < position['stop_price']:
                position['stop_price'] = new_stop
    
    def _update_performance_metrics(self):
        """Update bot performance statistics"""
        if not self.trade_history:
            return
        
        recent_trades = self.trade_history[-20:]  # Last 20 trades
        
        wins = [t for t in recent_trades if t['pnl_pct'] > 0]
        losses = [t for t in recent_trades if t['pnl_pct'] <= 0]
        
        self.win_rate = (len(wins) / len(recent_trades)) * 100
        self.avg_win = np.mean([t['pnl_pct'] for t in wins]) * 100 if wins else 0
        self.avg_loss = np.mean([t['pnl_pct'] for t in losses]) * 100 if losses else 0
    
    async def main_trading_loop(self):
        """Main bot execution loop"""
        logger.info("Starting Whale Hunter Bot main loop...")
        
        cycle_count = 0
        
        while True:
            try:
                cycle_count += 1
                
                # Get current market data
                current_price = await self.bybit.price("BTCUSDT")
                
                # Update data history
                self.price_history.append(current_price)
                
                # Simulate volume (in production, get real volume)
                volume = np.random.lognormal(8, 0.5)
                self.volume_history.append(volume)
                
                # Get orderbook for analysis
                orderbook_raw = await self.bybit._req(
                    "GET", "/v5/market/orderbook",
                    {"category": "linear", "symbol": "BTCUSDT", "limit": 25}
                )
                
                if orderbook_raw and 'result' in orderbook_raw:
                    orderbook = {
                        'bids': [[float(b[0]), float(b[1])] for b in orderbook_raw['result']['b']],
                        'asks': [[float(a[0]), float(a[1])] for a in orderbook_raw['result']['a']]
                    }
                else:
                    logger.warning("Failed to get orderbook data")
                    await asyncio.sleep(5)
                    continue
                
                # Whale detection
                signal = await self.detect_whale_activity(orderbook)
                
                # Log cycle info
                if cycle_count % 10 == 0:
                    logger.info(f"Cycle {cycle_count} - Price: ${current_price:.2f}, "
                              f"Whale Confidence: {signal.confidence:.2f}")
                
                # Execute whale hunt if detected
                if signal.detected and not self.active_position:
                    await self.execute_whale_hunt(signal, current_price)
                
                # Manage existing position
                await self.manage_active_position()
                
                # Sleep until next cycle (aim for 2-3 second intervals)
                await asyncio.sleep(2.5)
                
            except KeyboardInterrupt:
                logger.info("Bot stopped by user")
                break
            except Exception as e:
                logger.error(f"Main loop error: {e}")