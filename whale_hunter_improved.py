"""
WHALE HUNTER - Improved Version
===============================
Fixes critical issues and improves architecture
"""

import asyncio
import time
import numpy as np
from collections import deque
from typing import Dict, Optional, Tuple, List, Union
from dataclasses import dataclass
import hashlib
import logging
from decimal import Decimal

# Configure logging with more detail
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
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
    """Trading configuration with validation"""
    max_position_pct: float = 0.05
    base_leverage: int = 10
    max_leverage: int = 25
    min_position_size: float = 0.001
    max_position_size: float = 1.0
    api_rate_limit: int = 10
    
    # Risk management
    max_daily_loss_pct: float = 0.05  # 5% max daily loss
    max_drawdown_pct: float = 0.10    # 10% max drawdown
    
    # Technical parameters
    min_edge_threshold: float = 0.0012
    confidence_threshold: float = 0.6
    trailing_stop_pct: float = 0.003  # 0.3%
    
    def __post_init__(self):
        """Validate configuration parameters"""
        if self.max_position_pct <= 0 or self.max_position_pct > 1:
            raise ValueError("max_position_pct must be between 0 and 1")
        if self.base_leverage < 1 or self.max_leverage < self.base_leverage:
            raise ValueError("Invalid leverage configuration")

@dataclass
class MarketData:
    """Structured market data"""
    timestamp: float
    price: float
    volume: float
    orderbook: Dict
    
    def is_valid(self) -> bool:
        """Validate market data"""
        if self.price <= 0 or self.volume < 0:
            return False
        return DataValidator.validate_orderbook(self.orderbook)

@dataclass
class WhaleSignal:
    """Enhanced whale detection results"""
    detected: bool
    confidence: float
    edge_strength: float
    entry_timeframe: str
    position_size_multiplier: float
    stop_loss_distance: float
    take_profit_targets: List[float]
    institutional_flow: str
    metadata: Dict = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}

@dataclass 
class Position:
    """Position data structure"""
    symbol: str
    side: str
    size: float
    entry_price: float
    stop_price: float
    tp_prices: List[float]
    entry_time: float
    signal_confidence: float
    leverage: int
    
    def calculate_pnl(self, current_price: float) -> Tuple[float, float]:
        """Calculate P&L correctly for both long and short positions"""
        if self.side == "Buy":
            pnl_pct = (current_price - self.entry_price) / self.entry_price
            pnl_usd = self.size * (current_price - self.entry_price)
        else:  # Sell/Short
            pnl_pct = (self.entry_price - current_price) / self.entry_price
            pnl_usd = self.size * (self.entry_price - current_price)
        
        return pnl_pct, pnl_usd

# ==============================================================================
# VALIDATION AND UTILITIES
# ==============================================================================

class DataValidator:
    """Data validation utilities"""
    
    @staticmethod
    def validate_orderbook(orderbook: Dict, min_levels: int = 5) -> bool:
        """Validate orderbook structure and data consistency"""
        if not isinstance(orderbook, dict):
            logger.warning("Orderbook is not a dictionary")
            return False
        
        bids = orderbook.get('bids', [])
        asks = orderbook.get('asks', [])
        
        if len(bids) < min_levels or len(asks) < min_levels:
            logger.warning(f"Insufficient orderbook levels: {len(bids)} bids, {len(asks)} asks")
            return False
        
        try:
            # Check if prices are properly ordered
            for i in range(1, min_levels):
                if float(bids[i][0]) >= float(bids[i-1][0]):  # Bids should decrease
                    logger.warning("Invalid bid ordering in orderbook")
                    return False
                if float(asks[i][0]) <= float(asks[i-1][0]):  # Asks should increase
                    logger.warning("Invalid ask ordering in orderbook")
                    return False
            
            # Check spread reasonableness
            best_bid = float(bids[0][0])
            best_ask = float(asks[0][0])
            spread_pct = (best_ask - best_bid) / best_bid
            
            if spread_pct > 0.01:  # 1% spread seems too wide
                logger.warning(f"Unusually wide spread: {spread_pct:.4f}")
                return False
                
        except (ValueError, IndexError, KeyError) as e:
            logger.error(f"Orderbook validation error: {e}")
            return False
        
        return True
    
    @staticmethod
    def validate_position_size(size: float, balance: float, 
                             price: float, config: TradingConfig) -> float:
        """Validate and adjust position size within limits"""
        max_size = (balance * config.max_position_pct) / price
        min_size = config.min_position_size
        
        validated_size = max(min_size, min(size, max_size))
        
        if validated_size != size:
            logger.warning(f"Position size adjusted from {size:.6f} to {validated_size:.6f}")
        
        return validated_size

# ==============================================================================
# IMPROVED ALGORITHMS
# ==============================================================================

class ImprovedOrderbookDNA:
    """Enhanced orderbook fingerprinting with dynamic precision"""
    
    @staticmethod
    def generate_dna(orderbook: Dict, levels: int = 10, base_price: float = None) -> str:
        """Generate DNA with dynamic precision based on asset price"""
        try:
            if not DataValidator.validate_orderbook(orderbook, levels):
                return "0000000000000000"
            
            bids = orderbook.get('bids', [])[:levels]
            asks = orderbook.get('asks', [])[:levels]
            
            # Dynamic precision based on price range
            if base_price is None:
                base_price = float(bids[0][0])
            
            # Use adaptive precision: 0.01% of price
            precision = max(0.01, base_price * 0.0001)
            
            # Price level clustering with adaptive precision
            bid_prices = [round(float(b[0]) / precision) * precision for b in bids]
            ask_prices = [round(float(a[0]) / precision) * precision for a in asks]
            
            # Volume distribution with proper scaling
            max_vol = max([float(b[1]) for b in bids] + [float(a[1]) for a in asks])
            vol_scale = 1000 / max_vol if max_vol > 0 else 1
            
            bid_vols = [min(999, round(float(b[1]) * vol_scale)) for b in bids]
            ask_vols = [min(999, round(float(a[1]) * vol_scale)) for a in asks]
            
            # Create DNA sequence
            dna_components = bid_prices + ask_prices + bid_vols + ask_vols
            dna_string = ''.join(str(int(x)) for x in dna_components)
            
            # Hash to fixed length with better distribution
            return hashlib.sha256(dna_string.encode()).hexdigest()[:16]
            
        except Exception as e:
            logger.error(f"DNA generation failed: {e}")
            return "0000000000000000"

def improved_quantum_edge(book_bybit: np.ndarray, book_binance: np.ndarray, 
                         latency_ms: float) -> Tuple[int, float]:
    """
    Improved cross-exchange edge detection with confidence score
    Returns: (signal, confidence)
    """
    try:
        # Basic validation
        if len(book_bybit) < 4 or len(book_binance) < 4:
            return 0, 0.0
        
        # Micro-structure analysis
        mid_bybit = (book_bybit[0] + book_bybit[1]) / 2
        mid_binance = (book_binance[0] + book_binance[1]) / 2
        
        # Improved orderbook slopes
        bid_slope_bb = book_bybit[2] / (book_bybit[0] + 1e-8)
        ask_slope_bb = book_bybit[3] / (book_bybit[1] + 1e-8)
        bid_slope_bn = book_binance[2] / (book_binance[0] + 1e-8)
        ask_slope_bn = book_binance[3] / (book_binance[1] + 1e-8)
        
        # Enhanced imbalance calculation
        imb_bybit = (book_bybit[2] - book_bybit[3]) / (book_bybit[2] + book_bybit[3] + 1e-8)
        imb_binance = (book_binance[2] - book_binance[3]) / (book_binance[2] + book_binance[3] + 1e-8)
        flux = imb_bybit - imb_binance
        
        # Fair value delta with bounds checking
        if mid_bybit <= 0:
            return 0, 0.0
        fair_delta = (mid_bybit - mid_binance) / mid_bybit
        
        # Slope divergence
        slope_div = (bid_slope_bb - bid_slope_bn) - (ask_slope_bb - ask_slope_bn)
        
        # Enhanced cost model
        EDGE_FEE = 0.0006
        EDGE_SLIP = max(0.0001, latency_ms * 1e-6)  # Dynamic slippage
        latency_penalty = min(0.001, latency_ms * 1e-5)  # Cap penalty
        
        # Calculate net edge
        net_edge = fair_delta + 0.4 * flux + 0.3 * slope_div - EDGE_FEE - EDGE_SLIP - latency_penalty
        
        # Confidence calculation
        edge_magnitude = abs(net_edge)
        confidence = min(1.0, edge_magnitude / 0.002)  # Scale confidence
        
        # Signal generation with higher threshold
        MIN_EDGE = 0.0015  # Increased threshold
        if net_edge > MIN_EDGE:
            return 1, confidence
        elif net_edge < -MIN_EDGE:
            return -1, confidence
        else:
            return 0, confidence
            
    except Exception as e:
        logger.error(f"Quantum edge calculation error: {e}")
        return 0, 0.0

# ==============================================================================
# SPECIALIZED COMPONENTS
# ==============================================================================

class RiskManager:
    """Advanced risk management"""
    
    def __init__(self, config: TradingConfig):
        self.config = config
        self.daily_pnl = 0.0
        self.peak_balance = 0.0
        self.last_reset = time.time()
    
    def validate_trade(self, signal: WhaleSignal, balance: float, 
                      current_positions: int = 0) -> Tuple[bool, str]:
        """Comprehensive trade validation"""
        
        # Check daily reset
        if time.time() - self.last_reset > 86400:  # 24 hours
            self.daily_pnl = 0.0
            self.last_reset = time.time()
        
        # Update peak balance
        self.peak_balance = max(self.peak_balance, balance)
        
        # Daily loss limit
        daily_loss_limit = balance * self.config.max_daily_loss_pct
        if self.daily_pnl < -daily_loss_limit:
            return False, "Daily loss limit exceeded"
        
        # Drawdown limit
        current_drawdown = (self.peak_balance - balance) / self.peak_balance
        if current_drawdown > self.config.max_drawdown_pct:
            return False, "Maximum drawdown exceeded"
        
        # Position limits
        if current_positions >= 3:  # Max 3 concurrent positions
            return False, "Maximum concurrent positions reached"
        
        # Signal quality
        if signal.confidence < self.config.confidence_threshold:
            return False, "Signal confidence too low"
        
        return True, "Trade approved"
    
    def update_pnl(self, pnl: float):
        """Update daily P&L tracking"""
        self.daily_pnl += pnl

class WhaleDetector:
    """Specialized whale detection with improved algorithms"""
    
    def __init__(self, config: TradingConfig):
        self.config = config
        self.dna_history = deque(maxlen=50)
        self.mutation_history = deque(maxlen=20)
        self.last_dna = None
    
    def detect_whale_activity(self, market_data: MarketData) -> WhaleSignal:
        """Enhanced whale detection with multiple signals"""
        
        if not market_data.is_valid():
            return self._neutral_signal()
        
        # DNA analysis
        current_dna = ImprovedOrderbookDNA.generate_dna(
            market_data.orderbook, base_price=market_data.price
        )
        
        mutation_rate = 0.0
        if self.last_dna:
            mutations = sum(c1 != c2 for c1, c2 in zip(self.last_dna, current_dna))
            mutation_rate = mutations / len(current_dna)
            self.mutation_history.append(mutation_rate)
        
        self.last_dna = current_dna
        self.dna_history.append(current_dna)
        
        # Institutional pattern detection
        institutional_detected = self._detect_institutional_pattern()
        
        # Combine signals
        base_confidence = 0.0
        
        # DNA mutation confidence
        if mutation_rate > 0.3:
            base_confidence += 0.25
        
        # Institutional pattern confidence
        if institutional_detected:
            base_confidence += 0.30
        
        # Additional technical signals would go here
        # (volume analysis, price action, etc.)
        
        whale_detected = base_confidence > self.config.confidence_threshold
        
        return WhaleSignal(
            detected=whale_detected,
            confidence=base_confidence,
            edge_strength=0,  # Would be calculated from real cross-exchange data
            entry_timeframe=self._determine_timeframe(base_confidence),
            position_size_multiplier=min(2.0, base_confidence * 1.5),
            stop_loss_distance=self._calculate_stop_distance(base_confidence),
            take_profit_targets=self._calculate_tp_targets(base_confidence),
            institutional_flow=self._determine_flow(mutation_rate),
            metadata={'mutation_rate': mutation_rate, 'dna': current_dna}
        )
    
    def _detect_institutional_pattern(self) -> bool:
        """Detect institutional patterns in DNA mutations"""
        if len(self.mutation_history) < 5:
            return False
        
        recent_mutations = list(self.mutation_history)[-5:]
        
        # Pattern: High mutation followed by stabilization
        spike_detected = any(m > 0.4 for m in recent_mutations[-2:])
        stabilization = all(m < 0.2 for m in recent_mutations[-3:-1])
        
        return spike_detected and stabilization
    
    def _neutral_signal(self) -> WhaleSignal:
        """Return neutral signal for invalid data"""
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
    
    def _calculate_stop_distance(self, confidence: float) -> float:
        """Calculate dynamic stop loss distance"""
        base_stop = 0.005  # 0.5%
        return max(0.002, base_stop - confidence * 0.003)
    
    def _calculate_tp_targets(self, confidence: float) -> List[float]:
        """Calculate dynamic take profit targets"""
        if confidence > 0.85:
            return [0.004, 0.008, 0.012]
        elif confidence > 0.75:
            return [0.005, 0.010, 0.015]
        else:
            return [0.006, 0.012, 0.018]
    
    def _determine_flow(self, mutation_rate: float) -> str:
        """Determine institutional flow direction"""
        if mutation_rate > 0.5:
            return "buying"
        elif mutation_rate > 0.3:
            return "selling"
        else:
            return "neutral"

# ==============================================================================
# IMPROVED POSITION MANAGER
# ==============================================================================

class PositionManager:
    """Enhanced position management with proper P&L calculation"""
    
    def __init__(self, config: TradingConfig):
        self.config = config
        self.active_positions: Dict[str, Position] = {}
        self.position_history = []
    
    def create_position(self, symbol: str, side: str, size: float, 
                       entry_price: float, signal: WhaleSignal, leverage: int) -> Position:
        """Create new position with proper validation"""
        
        # Validate size
        validated_size = DataValidator.validate_position_size(
            size, entry_price * size, entry_price, self.config
        )
        
        # Calculate stop and targets
        if side == "Buy":
            stop_price = entry_price * (1 - signal.stop_loss_distance)
            tp_prices = [entry_price * (1 + tp) for tp in signal.take_profit_targets]
        else:
            stop_price = entry_price * (1 + signal.stop_loss_distance)
            tp_prices = [entry_price * (1 - tp) for tp in signal.take_profit_targets]
        
        position = Position(
            symbol=symbol,
            side=side,
            size=validated_size,
            entry_price=entry_price,
            stop_price=stop_price,
            tp_prices=tp_prices,
            entry_time=time.time(),
            signal_confidence=signal.confidence,
            leverage=leverage
        )
        
        self.active_positions[symbol] = position
        logger.info(f"Position created: {side} {validated_size:.6f} {symbol} @ {entry_price:.2f}")
        
        return position
    
    def update_trailing_stop(self, symbol: str, current_price: float):
        """Update trailing stop with correct calculation"""
        if symbol not in self.active_positions:
            return
        
        position = self.active_positions[symbol]
        trail_pct = self.config.trailing_stop_pct
        
        if position.side == "Buy":
            new_stop = current_price * (1 - trail_pct)
            if new_stop > position.stop_price:
                position.stop_price = new_stop
                logger.debug(f"Trailing stop updated for {symbol}: {new_stop:.2f}")
        else:
            new_stop = current_price * (1 + trail_pct)
            if new_stop < position.stop_price:
                position.stop_price = new_stop
                logger.debug(f"Trailing stop updated for {symbol}: {new_stop:.2f}")
    
    def check_exit_conditions(self, symbol: str, current_price: float) -> Tuple[bool, str]:
        """Check if position should be closed"""
        if symbol not in self.active_positions:
            return False, ""
        
        position = self.active_positions[symbol]
        
        # Check stop loss
        if ((position.side == "Buy" and current_price <= position.stop_price) or
            (position.side == "Sell" and current_price >= position.stop_price)):
            return True, "STOP_LOSS"
        
        # Check take profits
        for i, tp_price in enumerate(position.tp_prices):
            if ((position.side == "Buy" and current_price >= tp_price) or
                (position.side == "Sell" and current_price <= tp_price)):
                return True, f"TP{i+1}"
        
        # Check time-based exit (5 minutes max)
        if time.time() - position.entry_time > 300:
            return True, "TIME_EXIT"
        
        return False, ""
    
    def close_position(self, symbol: str, exit_price: float, reason: str) -> Optional[Dict]:
        """Close position and calculate final P&L"""
        if symbol not in self.active_positions:
            return None
        
        position = self.active_positions[symbol]
        pnl_pct, pnl_usd = position.calculate_pnl(exit_price)
        
        trade_record = {
            'timestamp': time.time(),
            'symbol': symbol,
            'side': position.side,
            'entry_price': position.entry_price,
            'exit_price': exit_price,
            'size': position.size,
            'pnl_pct': pnl_pct,
            'pnl_usd': pnl_usd,
            'reason': reason,
            'confidence': position.signal_confidence,
            'leverage': position.leverage,
            'duration': time.time() - position.entry_time
        }
        
        self.position_history.append(trade_record)
        del self.active_positions[symbol]
        
        logger.info(f"Position closed: {reason} - P&L: {pnl_pct*100:+.2f}% (${pnl_usd:+.2f})")
        
        return trade_record

# ==============================================================================
# USAGE EXAMPLE
# ==============================================================================

if __name__ == "__main__":
    # Example configuration
    config = TradingConfig(
        max_position_pct=0.03,  # 3% max position
        base_leverage=5,
        max_leverage=15,
        confidence_threshold=0.7
    )
    
    # Initialize components
    risk_manager = RiskManager(config)
    whale_detector = WhaleDetector(config)
    position_manager = PositionManager(config)
    
    logger.info("Improved Whale Hunter Bot initialized")
    logger.info(f"Configuration: {config}")
    
    # Example market data (would come from real API)
    sample_orderbook = {
        'bids': [[50000, 1.5], [49995, 2.0], [49990, 1.8], [49985, 2.2], [49980, 1.9]],
        'asks': [[50005, 1.6], [50010, 1.9], [50015, 2.1], [50020, 1.7], [50025, 2.0]]
    }
    
    market_data = MarketData(
        timestamp=time.time(),
        price=50000.0,
        volume=1500.0,
        orderbook=sample_orderbook
    )
    
    # Test whale detection
    signal = whale_detector.detect_whale_activity(market_data)
    logger.info(f"Whale signal: {signal}")
    
    # Test risk validation
    is_valid, reason = risk_manager.validate_trade(signal, 10000.0)
    logger.info(f"Trade validation: {is_valid} - {reason}")