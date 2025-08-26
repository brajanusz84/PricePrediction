import asyncio
import logging
import time
from collections import deque, defaultdict
from dataclasses import dataclass
from typing import Dict, Optional, Tuple, List

import numpy as np
from numba import njit, prange

try:
	from bybit_v5_rocket_plus import BybitRocket
except Exception:  # pragma: no cover
	BybitRocket = None  # type: ignore

try:
	import orjson
except Exception:  # pragma: no cover
	orjson = None  # type: ignore

# ==============================================================================
# LOGGER
# ==============================================================================

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ==============================================================================
# CONFIG
# ==============================================================================

@dataclass
class WhaleHunterConfig:
	symbols: List[str]
	min_whale_usd: float = 50_000.0
	max_whale_usd: float = 2_000_000.0
	adaptive_target_percentile: float = 0.95
	adaptive_decay: float = 0.03
	min_events_for_adaptation: int = 50
	# candle settings
	candle_seconds: int = 60
	rollup_minutes: Tuple[int, int] = (15, 30)
	# indicator lengths
	vpt_len: int = 50
	vortex_len: int = 14
	rwi_len: int = 14
	choppiness_len: int = 14
	# alerting
	enable_alerts: bool = True

# ==============================================================================
# NUMBA-ACCELERATED INDICATORS
# ==============================================================================

@njit(cache=True)
def _safe_div(a: float, b: float) -> float:
	return a / b if b != 0.0 else 0.0

@njit(cache=True)
def choppiness_index(high: np.ndarray, low: np.ndarray, close: np.ndarray, length: int) -> float:
	start = max(0, close.size - length)
	tr_sum = 0.0
	highest = -1e308
	lowest = 1e308
	prev_close = close[start]
	for i in range(start, close.size):
		tr1 = high[i] - low[i]
		tr2 = abs(high[i] - prev_close)
		tr3 = abs(low[i] - prev_close)
		tr = max(tr1, tr2, tr3)
		tr_sum += tr
		if high[i] > highest:
			highest = high[i]
		if low[i] < lowest:
			lowest = low[i]
		prev_close = close[i]
	if tr_sum <= 0 or highest <= lowest:
		return 100.0
	ratio = tr_sum / (highest - lowest)
	# 100 * log10(ratio) / log10(length)
	# Use natural log and change base: log10(x) = ln(x)/ln(10)
	ln10 = 2.302585092994046
	value = 100.0 * (np.log(ratio) / ln10) / (np.log(length) / ln10)
	return max(0.0, min(100.0, value))

@njit(cache=True)
def vpt_value(close: np.ndarray, volume: np.ndarray, length: int) -> float:
	start = max(1, close.size - length)
	vpt = 0.0
	prev_close = close[start-1]
	for i in range(start, close.size):
		change = _safe_div(close[i] - prev_close, prev_close)
		vpt += change * volume[i]
		prev_close = close[i]
	return vpt

@njit(cache=True)
def vortex_indicator(high: np.ndarray, low: np.ndarray, close: np.ndarray, length: int) -> Tuple[float, float]:
	start = max(1, close.size - length)
	tr_sum = 0.0
	vm_plus = 0.0
	vm_minus = 0.0
	for i in range(start, close.size):
		tr1 = high[i] - low[i]
		tr2 = abs(high[i] - close[i-1])
		tr3 = abs(low[i] - close[i-1])
		tr = max(tr1, tr2, tr3)
		tr_sum += tr
		vm_plus += abs(high[i] - low[i-1])
		vm_minus += abs(low[i] - high[i-1])
	if tr_sum == 0.0:
		return 0.0, 0.0
	return vm_plus / tr_sum, vm_minus / tr_sum

@njit(cache=True)
def rwi_value(high: np.ndarray, low: np.ndarray, close: np.ndarray, length: int) -> Tuple[float, float]:
	# Random Walk Index Upper/Lower over window
	n = min(length, close.size)
	if n < 2:
		return 0.0, 0.0
	rwi_high = 0.0
	rwi_low = 0.0
	for k in range(2, n + 1):
		std = np.std(close[-k:])
		if std == 0.0:
			continue
		rwi_h = (high[-1] - low[-k]) / (std * np.sqrt(k))
		rwi_l = (high[-k] - low[-1]) / (std * np.sqrt(k))
		if rwi_h > rwi_high:
			rwi_high = rwi_h
		if rwi_l > rwi_low:
			rwi_low = rwi_l
	return rwi_high, rwi_low

# ==============================================================================
# ADAPTIVE THRESHOLD
# ==============================================================================

@njit(cache=True)
def ewma_adaptive_threshold(prev_mu: float, prev_sigma: float, x: float, alpha: float,
                          min_v: float, max_v: float) -> Tuple[float, float, float]:
	mu = (1 - alpha) * prev_mu + alpha * x
	dev = x - mu
	sigma = (1 - alpha) * prev_sigma + alpha * abs(dev)
	# target as mu + 4*sigma, clamped
	target = mu + 4.0 * sigma
	if target < min_v:
		target = min_v
	if target > max_v:
		target = max_v
	return mu, sigma, target

# ==============================================================================
# DATA STRUCTURES
# ==============================================================================

class CandleBuffers:
	def __init__(self, maxlen: int = 1024) -> None:
		self.open: deque = deque(maxlen=maxlen)
		self.high: deque = deque(maxlen=maxlen)
		self.low: deque = deque(maxlen=maxlen)
		self.close: deque = deque(maxlen=maxlen)
		self.volume: deque = deque(maxlen=maxlen)

	def append(self, o: float, h: float, l: float, c: float, v: float) -> None:
		self.open.append(o)
		self.high.append(h)
		self.low.append(l)
		self.close.append(c)
		self.volume.append(v)

	def to_arrays(self) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
		return (
			np.frombuffer(np.array(self.open, dtype=np.float64).data, dtype=np.float64).copy(),
			np.frombuffer(np.array(self.high, dtype=np.float64).data, dtype=np.float64).copy(),
			np.frombuffer(np.array(self.low, dtype=np.float64).data, dtype=np.float64).copy(),
			np.frombuffer(np.array(self.close, dtype=np.float64).data, dtype=np.float64).copy(),
			np.frombuffer(np.array(self.volume, dtype=np.float64).data, dtype=np.float64).copy(),
		)

# ==============================================================================
# CORE BOT
# ==============================================================================

class WhaleHunter:
	def __init__(self, config: WhaleHunterConfig) -> None:
		self.cfg = config
		self.trade_buffers: Dict[str, deque] = {s: deque(maxlen=10_000) for s in self.cfg.symbols}
		self.candles_1m: Dict[str, CandleBuffers] = {s: CandleBuffers(maxlen=5_000) for s in self.cfg.symbols}
		self.candles_rollup: Dict[Tuple[str, int], CandleBuffers] = {}
		for s in self.cfg.symbols:
			for m in self.cfg.rollup_minutes:
				self.candles_rollup[(s, m)] = CandleBuffers(maxlen=2_000)

		# adaptive stats per symbol
		self.mu: Dict[str, float] = defaultdict(lambda: self.cfg.min_whale_usd)
		self.sigma: Dict[str, float] = defaultdict(lambda: self.cfg.min_whale_usd * 0.2)
		self.dynamic_target: Dict[str, float] = defaultdict(lambda: self.cfg.min_whale_usd)
		self.events_seen: Dict[str, int] = defaultdict(int)

		self.rocket = None
		if BybitRocket is not None:
			self.rocket = BybitRocket()

	async def start(self) -> None:
		if self.rocket is None:
			logger.warning("BybitRocket not available in environment; running in offline mode")
			return
		# NOTE: Actual subscription depends on BybitRocket API; placeholder here
		# self.rocket.subscribe_trades(self.cfg.symbols, callback=self.on_trade)
		logger.info("WhaleHunter initialized; awaiting trades...")

	async def on_trade(self, symbol: str, price: float, qty: float, side: str, ts_ms: int) -> None:
		# Push to trade buffer
		notional = price * qty
		self.trade_buffers[symbol].append((ts_ms, price, qty, notional, 1 if side == 'Buy' else -1))

		# Update adaptive threshold
		mu, sigma, target = ewma_adaptive_threshold(
			self.mu[symbol], self.sigma[symbol], notional, self.cfg.adaptive_decay,
			self.cfg.min_whale_usd, self.cfg.max_whale_usd
		)
		self.mu[symbol], self.sigma[symbol], self.dynamic_target[symbol] = mu, sigma, target
		self.events_seen[symbol] += 1

		# Whale detection
		if self.events_seen[symbol] >= self.cfg.min_events_for_adaptation:
			th = self.dynamic_target[symbol]
		else:
			th = self.cfg.min_whale_usd

		if notional >= th:
			await self._handle_whale(symbol, price, qty, notional, side, ts_ms, th)

		# Aggregate into 1m candle
		await self._aggregate_1m(symbol, price, qty, ts_ms)

	async def _handle_whale(self, symbol: str, price: float, qty: float, notional: float, side: str, ts_ms: int, threshold: float) -> None:
		payload = {
			"t": ts_ms,
			"symbol": symbol,
			"price": price,
			"qty": qty,
			"notional": notional,
			"side": side,
			"threshold": threshold,
			"mu": self.mu[symbol],
			"sigma": self.sigma[symbol],
		}
		if self.cfg.enable_alerts and orjson is not None:
			msg = orjson.dumps(payload)
			logger.info(f"WHALE {symbol}: {notional:.0f} >= {threshold:.0f} | {side}")
			# Here you could publish to a queue/telegram with msg
		else:
			logger.info(f"WHALE {symbol}: {payload}")

	async def _aggregate_1m(self, symbol: str, price: float, qty: float, ts_ms: int) -> None:
		bucket = (ts_ms // 1000) // self.cfg.candle_seconds
		cb = self.candles_1m[symbol]
		# If new candle
		if len(cb.close) == 0 or getattr(self, f"_last_bucket_{symbol}", None) != bucket:
			setattr(self, f"_last_bucket_{symbol}", bucket)
			# start new candle
			cb.append(price, price, price, price, qty)
		else:
			# update current candle
			idx = -1
			h = max(cb.high[idx], price)
			l = min(cb.low[idx], price)
			c = price
			v = cb.volume[idx] + qty
			# replace last by popping and appending updated values
			cb.open.pop(); cb.high.pop(); cb.low.pop(); cb.close.pop(); cb.volume.pop()
			cb.append(cb.open[idx], h, l, c, v)

		# rollups for 15m/30m
		await self._rollup(symbol)

	async def _rollup(self, symbol: str) -> None:
		o, h, l, c, v = self.candles_1m[symbol].to_arrays()
		if o.size == 0:
			return
		for minutes in self.cfg.rollup_minutes:
			win = minutes
			if o.size < win:
				continue
			ro = o[-win]
			rh = np.max(h[-win:])
			rl = np.min(l[-win:])
			rc = c[-1]
			rv = np.sum(v[-win:])
			self.candles_rollup[(symbol, minutes)].append(ro, rh, rl, rc, rv)

	def indicators(self, symbol: str) -> Dict[str, Dict[str, float]]:
		# Compute indicators on 1m, and last values of 15m/30m
		result: Dict[str, Dict[str, float]] = {}
		for tf_label, source in [("1m", self.candles_1m[symbol])]:
			o, h, l, c, v = source.to_arrays()
			if c.size < 5:
				continue
			ci = choppiness_index(h, l, c, self.cfg.choppiness_len)
			vpt = vpt_value(c, v, self.cfg.vpt_len)
			vi_plus, vi_minus = vortex_indicator(h, l, c, self.cfg.vortex_len)
			rwi_h, rwi_l = rwi_value(h, l, c, self.cfg.rwi_len)
			result[tf_label] = {
				"choppiness": float(ci),
				"vpt": float(vpt),
				"vi_plus": float(vi_plus),
				"vi_minus": float(vi_minus),
				"rwi_high": float(rwi_h),
				"rwi_low": float(rwi_l),
			}
		# Optionally add rollups snapshots
		for minutes in self.cfg.rollup_minutes:
			o, h, l, c, v = self.candles_rollup[(symbol, minutes)].to_arrays()
			if c.size < 5:
				continue
			ci = choppiness_index(h, l, c, self.cfg.choppiness_len)
			vpt = vpt_value(c, v, self.cfg.vpt_len)
			vi_plus, vi_minus = vortex_indicator(h, l, c, self.cfg.vortex_len)
			rwi_h, rwi_l = rwi_value(h, l, c, self.cfg.rwi_len)
			result[f"{minutes}m"] = {
				"choppiness": float(ci),
				"vpt": float(vpt),
				"vi_plus": float(vi_plus),
				"vi_minus": float(vi_minus),
				"rwi_high": float(rwi_h),
				"rwi_low": float(rwi_l),
			}
		return result

# ==============================================================================
# CLI
# ==============================================================================

async def main() -> None:
	symbols = ["BTCUSDT", "ETHUSDT"]
	cfg = WhaleHunterConfig(symbols=symbols)
	bot = WhaleHunter(cfg)
	await bot.start()
	# In real run, BybitRocket would call on_trade; here simulate a couple trades
	start_ts = int(time.time() * 1000)
	for i in range(200):
		price = 60_000.0 + np.random.randn() * 50.0
		qty = max(0.001, abs(np.random.randn()) * 0.05)
		side = 'Buy' if np.random.rand() > 0.5 else 'Sell'
		ts = start_ts + i * 500
		await bot.on_trade("BTCUSDT", float(price), float(qty), side, ts)
	# Print indicators snapshot
	ind = bot.indicators("BTCUSDT")
	logger.info(f"Indicators snapshot: {ind}")

if __name__ == "__main__":
	try:
		asyncio.run(main())
	except KeyboardInterrupt:
		logger.info("Shutting down WhaleHunter")