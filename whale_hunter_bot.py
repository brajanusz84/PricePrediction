import asyncio
import logging
import time
import os
from collections import deque, defaultdict
from dataclasses import dataclass
from typing import Dict, Optional, Tuple, List, Any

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
	"""Runtime configuration loaded from environment with safe defaults."""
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
	# risk & execution
	risk_per_trade: float = 0.01
	max_concurrent_positions: int = 2
	default_leverage: int = 3
	max_account_risk_usd: float = 1_000.0
	rebalance_minutes: int = 60
	order_slippage_bp: float = 5.0
	# exchange / auth
	api_key: str = ""
	api_secret: str = ""

	@staticmethod
	def _get_env_float(name: str, default: float) -> float:
		try:
			return float(os.getenv(name, str(default)))
		except Exception:
			return default

	@staticmethod
	def _get_env_int(name: str, default: int) -> int:
		try:
			return int(os.getenv(name, str(default)))
		except Exception:
			return default

	@staticmethod
	def _get_env_bool(name: str, default: bool) -> bool:
		val = os.getenv(name)
		if val is None:
			return default
		return val.lower() in ("1", "true", "yes", "on")

	@classmethod
	def from_env(cls, fallback_symbols: Optional[List[str]] = None) -> "WhaleHunterConfig":
		symbols_env = os.getenv("SYMBOLS", "")
		symbols = [s.strip() for s in symbols_env.split(",") if s.strip()] or (fallback_symbols or ["BTCUSDT", "ETHUSDT"])
		return cls(
			symbols=symbols,
			min_whale_usd=cls._get_env_float("MIN_WHALE_USD", 50_000.0),
			max_whale_usd=cls._get_env_float("MAX_WHALE_USD", 2_000_000.0),
			adaptive_target_percentile=cls._get_env_float("ADAPTIVE_PERCENTILE", 0.95),
			adaptive_decay=cls._get_env_float("ADAPTIVE_DECAY", 0.03),
			min_events_for_adaptation=cls._get_env_int("MIN_EVENTS_FOR_ADAPT", 50),
			candle_seconds=cls._get_env_int("CANDLE_SECONDS", 60),
			rollup_minutes=(cls._get_env_int("ROLLUP_A", 15), cls._get_env_int("ROLLUP_B", 30)),
			vpt_len=cls._get_env_int("VPT_LEN", 50),
			vortex_len=cls._get_env_int("VORTEX_LEN", 14),
			rwi_len=cls._get_env_int("RWI_LEN", 14),
			choppiness_len=cls._get_env_int("CHOP_LEN", 14),
			enable_alerts=cls._get_env_bool("ENABLE_ALERTS", True),
			risk_per_trade=cls._get_env_float("RISK_PER_TRADE", 0.01),
			max_concurrent_positions=cls._get_env_int("MAX_POSITIONS", 2),
			default_leverage=cls._get_env_int("DEFAULT_LEVERAGE", 3),
			max_account_risk_usd=cls._get_env_float("MAX_ACCOUNT_RISK_USD", 1_000.0),
			rebalance_minutes=cls._get_env_int("REBALANCE_MINUTES", 60),
			order_slippage_bp=cls._get_env_float("ORDER_SLIPPAGE_BP", 5.0),
			api_key=os.getenv("API_KEY", ""),
			api_secret=os.getenv("API_SECRET", ""),
		)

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
	"""In-memory rolling OHLCV buffers with conversion to numpy arrays."""
	def __init__(self, maxlen: int = 1024) -> None:
		self.open: deque = deque(maxlen=maxlen)
		self.high: deque = deque(maxlen=maxlen)
		self.low: deque = deque(maxlen=maxlen)
		self.close: deque = deque(maxlen=maxlen)
		self.volume: deque = deque(maxlen=maxlen)

	def append(self, o: float, h: float, l: float, c: float, v: float) -> None:
		self.open.append(float(o))
		self.high.append(float(h))
		self.low.append(float(l))
		self.close.append(float(c))
		self.volume.append(float(v))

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
	"""WhaleHunter: multi-loop, low-latency whale detection and trend filters.

	Loops:
	- market_selector_loop: selects fresh/active markets periodically
	- signal_loop: computes indicators and forms trade intents
	- risk_loop: validates balance, leverage, and position limits
	- order_loop: places/closes orders based on intents and risk approval
	- heartbeat_loop: liveness/metrics
	"""
	def __init__(self, config: WhaleHunterConfig) -> None:
		self.cfg = config
		self.trade_buffers: Dict[str, deque] = {s: deque(maxlen=10_000) for s in self.cfg.symbols}
		self.candles_1m: Dict[str, CandleBuffers] = {s: CandleBuffers(maxlen=5_000) for s in self.cfg.symbols}
		self.candles_rollup: Dict[Tuple[str, int], CandleBuffers] = {}
		for s in self.cfg.symbols:
			for m in self.cfg.rollup_minutes:
				self.candles_rollup[(s, m)] = CandleBuffers(maxlen=2_000)

		self.mu: Dict[str, float] = defaultdict(lambda: self.cfg.min_whale_usd)
		self.sigma: Dict[str, float] = defaultdict(lambda: self.cfg.min_whale_usd * 0.2)
		self.dynamic_target: Dict[str, float] = defaultdict(lambda: self.cfg.min_whale_usd)
		self.events_seen: Dict[str, int] = defaultdict(int)

		self.indicator_cache: Dict[str, Dict[str, Dict[str, float]]] = {}
		self.last_indicator_ts_ms: Dict[str, int] = defaultdict(int)
		self.selected_symbols: List[str] = list(self.cfg.symbols)
		self.open_positions: Dict[str, Dict[str, Any]] = {}
		self.trade_intents: asyncio.Queue = asyncio.Queue(maxsize=100)
		self.order_queue: asyncio.Queue = asyncio.Queue(maxsize=100)

		self.rocket = None
		if BybitRocket is not None:
			self.rocket = BybitRocket(api_key=self.cfg.api_key, api_secret=self.cfg.api_secret)

	async def start(self) -> None:
		if self.rocket is None:
			logger.warning("BybitRocket not available; offline mode (simulation)")
		# Start independent loops
		asyncio.create_task(self.market_selector_loop())
		asyncio.create_task(self.signal_loop())
		asyncio.create_task(self.risk_loop())
		asyncio.create_task(self.order_loop())
		asyncio.create_task(self.heartbeat_loop())
		logger.info("WhaleHunter started")

	async def market_selector_loop(self) -> None:
		"""Selects fresh/active markets periodically using simple heuristics.
		If exchange client is missing, keeps existing list.
		"""
		while True:
			try:
				if self.rocket is None:
					await asyncio.sleep(self.cfg.rebalance_minutes * 60)
					continue
				# Fetch tickers via blocking call; run in thread to avoid blocking loop
				def _fetch():
					return self.rocket.get_tickers()  # type: ignore[attr-defined]
				tickers = await asyncio.to_thread(_fetch)
				candidates = []
				for t in tickers:
					# Expected fields: symbol, quoteVolume, count, priceChangePercent, listAgeDays, spreadBp
					qv = float(t.get("quoteVolume", 0.0))
					cnt = float(t.get("count", 0.0))
					spread = float(t.get("spreadBp", 9999.0))
					age = float(t.get("listAgeDays", 0.0))
					if 14.0 <= age <= 180.0 and spread < 15.0:
						candidates.append((t.get("symbol", ""), qv, cnt))
				candidates.sort(key=lambda x: (x[1], x[2]), reverse=True)
				new_symbols = [s for s, _, _ in candidates[:20]]
				if new_symbols:
					self.selected_symbols = new_symbols
					logger.info(f"Selected symbols: {','.join(self.selected_symbols[:10])} ...")
			except Exception as e:
				logger.warning(f"market_selector_loop error: {e}")
			finally:
				await asyncio.sleep(self.cfg.rebalance_minutes * 60)

	async def signal_loop(self) -> None:
		"""Computes indicators and enqueues trade intents based on filters and whale flow."""
		while True:
			try:
				now_ms = int(time.time() * 1000)
				for symbol in list(self.selected_symbols):
					inds = self.indicators(symbol)
					self.indicator_cache[symbol] = inds
					self.last_indicator_ts_ms[symbol] = now_ms
					if "1m" in inds and str(self.cfg.rollup_minutes[0]) + "m" in inds and str(self.cfg.rollup_minutes[1]) + "m" in inds:
						one = inds["1m"]; f15 = inds[f"{self.cfg.rollup_minutes[0]}m"]; f30 = inds[f"{self.cfg.rollup_minutes[1]}m"]
						bias_long = one["vi_plus"] > one["vi_minus"] and f15["vi_plus"] > f15["vi_minus"] and f30["vi_plus"] > f30["vi_minus"]
						bias_short = one["vi_minus"] > one["vi_plus"] and f15["vi_minus"] > f15["vi_plus"] and f30["vi_minus"] > f30["vi_plus"]
						trend_ok = one["choppiness"] < 50.0 and f15["choppiness"] < 55.0
						vol_confirm = one["vpt"] > 0.0
						if trend_ok and vol_confirm:
							if bias_long and self._whale_bias(symbol) > 0:
								await self._enqueue_intent({"symbol": symbol, "side": "BUY", "ts": now_ms})
							elif bias_short and self._whale_bias(symbol) < 0:
								await self._enqueue_intent({"symbol": symbol, "side": "SELL", "ts": now_ms})
		except Exception as e:
				logger.warning(f"signal_loop error: {e}")
			finally:
				await asyncio.sleep(1.0)

	def _whale_bias(self, symbol: str) -> int:
		"""Returns +1 if recent whales mostly buys, -1 if sells, 0 otherwise."""
		buf = self.trade_buffers.get(symbol)
		if not buf or len(buf) < 5:
			return 0
		cut_ms = int(time.time() * 1000) - 60_000
		flow = 0.0
		count = 0
		for (ts, price, qty, notional, sign) in list(buf)[-200:]:
			if ts >= cut_ms:
				flow += sign * notional
				count += 1
		if count < 5:
			return 0
		return 1 if flow > 0 else (-1 if flow < 0 else 0)

	async def risk_loop(self) -> None:
		"""Validates risk and converts intents to orders only if limits allow."""
		while True:
			try:
				intent = await self.trade_intents.get()
				symbol = intent["symbol"]
				side = intent["side"]
				if len(self.open_positions) >= self.cfg.max_concurrent_positions:
					continue
				balance_usd = await self._get_balance_usd()
				if balance_usd <= 0:
					continue
				alloc = max(1.0, balance_usd * self.cfg.risk_per_trade)
				price = self._last_price(symbol)
				if price <= 0:
					continue
				qty = (alloc * self.cfg.default_leverage) / price
				if qty <= 0:
					continue
				if await self._ensure_leverage(symbol, self.cfg.default_leverage):
					order = {"symbol": symbol, "side": side, "qty": qty, "price": price, "ts": intent["ts"]}
					await self.order_queue.put(order)
			except Exception as e:
				logger.warning(f"risk_loop error: {e}")

	async def order_loop(self) -> None:
		"""Places and monitors orders; validates balance before and after actions."""
		while True:
			try:
				order = await self.order_queue.get()
				if self.rocket is None:
					self._record_position_sim(order)
					continue
				pre_balance = await self._get_balance_usd()
				if pre_balance <= 0:
					continue
				# place order (market with slippage guard handled by exchange)
				resp = await asyncio.to_thread(self.rocket.place_order, order["symbol"], order["side"], order["qty"], "market")  # type: ignore[attr-defined]
				self._record_position_live(order, resp)
				post_balance = await self._get_balance_usd()
				if post_balance < 0:
					logger.warning("Post-trade balance anomaly detected")
			except Exception as e:
				logger.warning(f"order_loop error: {e}")

	async def heartbeat_loop(self) -> None:
		while True:
			try:
				stats = {
					"symbols": len(self.selected_symbols),
					"positions": len(self.open_positions),
					"intents_q": self.trade_intents.qsize(),
					"orders_q": self.order_queue.qsize(),
				}
				logger.info(f"HB {stats}")
			except Exception as e:
				logger.warning(f"heartbeat error: {e}")
			finally:
				await asyncio.sleep(15.0)

	async def on_trade(self, symbol: str, price: float, qty: float, side: str, ts_ms: int) -> None:
		"""Ingest trade, update adaptive threshold, detect whales, and update candles."""
		notional = price * qty
		self.trade_buffers.setdefault(symbol, deque(maxlen=10_000)).append((ts_ms, price, qty, notional, 1 if side == 'Buy' else -1))
		mu, sigma, target = ewma_adaptive_threshold(
			self.mu[symbol], self.sigma[symbol], notional, self.cfg.adaptive_decay,
			self.cfg.min_whale_usd, self.cfg.max_whale_usd
		)
		self.mu[symbol], self.sigma[symbol], self.dynamic_target[symbol] = mu, sigma, target
		self.events_seen[symbol] += 1
		th = self.dynamic_target[symbol] if self.events_seen[symbol] >= self.cfg.min_events_for_adaptation else self.cfg.min_whale_usd
		if notional >= th:
			await self._handle_whale(symbol, price, qty, notional, side, ts_ms, th)
		await self._aggregate_1m(symbol, price, qty, ts_ms)

	async def _handle_whale(self, symbol: str, price: float, qty: float, notional: float, side: str, ts_ms: int, threshold: float) -> None:
		payload = {
			"t": ts_ms, "symbol": symbol, "price": price, "qty": qty, "notional": notional,
			"side": side, "threshold": threshold, "mu": self.mu[symbol], "sigma": self.sigma[symbol],
		}
		if self.cfg.enable_alerts and orjson is not None:
			_ = orjson.dumps(payload)
		logger.info(f"WHALE {symbol}: {notional:.0f} >= {threshold:.0f} | {side}")

	async def _aggregate_1m(self, symbol: str, price: float, qty: float, ts_ms: int) -> None:
		bucket = (ts_ms // 1000) // self.cfg.candle_seconds
		cb = self.candles_1m.setdefault(symbol, CandleBuffers(maxlen=5_000))
		if len(cb.close) == 0 or getattr(self, f"_last_bucket_{symbol}", None) != bucket:
			setattr(self, f"_last_bucket_{symbol}", bucket)
			cb.append(price, price, price, price, qty)
		else:
			idx = -1
			h = max(cb.high[idx], price)
			l = min(cb.low[idx], price)
			c = price
			v = cb.volume[idx] + qty
			cb.open.pop(); cb.high.pop(); cb.low.pop(); cb.close.pop(); cb.volume.pop()
			cb.append(cb.open[idx], h, l, c, v)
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
			rh = float(np.nan_to_num(np.max(h[-win:]), nan=0.0))
			rl = float(np.nan_to_num(np.min(l[-win:]), nan=0.0))
			rc = float(np.nan_to_num(c[-1], nan=0.0))
			rv = float(np.nan_to_num(np.sum(v[-win:]), nan=0.0))
			self.candles_rollup[(symbol, minutes)].append(ro, rh, rl, rc, rv)

	def indicators(self, symbol: str) -> Dict[str, Dict[str, float]]:
		"""Compute indicators on 1m and rollups with NaN-safe outputs."""
		result: Dict[str, Dict[str, float]] = {}
		for tf_label, source in [("1m", self.candles_1m.get(symbol, CandleBuffers()))]:
			o, h, l, c, v = source.to_arrays()
			if c.size < 5:
				continue
			ci = choppiness_index(h, l, c, self.cfg.choppiness_len)
			vpt = vpt_value(c, v, self.cfg.vpt_len)
			vi_plus, vi_minus = vortex_indicator(h, l, c, self.cfg.vortex_len)
			rwi_h, rwi_l = rwi_value(h, l, c, self.cfg.rwi_len)
			result[tf_label] = {
				"choppiness": float(np.nan_to_num(ci)),
				"vpt": float(np.nan_to_num(vpt)),
				"vi_plus": float(np.nan_to_num(vi_plus)),
				"vi_minus": float(np.nan_to_num(vi_minus)),
				"rwi_high": float(np.nan_to_num(rwi_h)),
				"rwi_low": float(np.nan_to_num(rwi_l)),
			}
		for minutes in self.cfg.rollup_minutes:
			o, h, l, c, v = self.candles_rollup[(symbol, minutes)].to_arrays()
			if c.size < 5:
				continue
			ci = choppiness_index(h, l, c, self.cfg.choppiness_len)
			vpt = vpt_value(c, v, self.cfg.vpt_len)
			vi_plus, vi_minus = vortex_indicator(h, l, c, self.cfg.vortex_len)
			rwi_h, rwi_l = rwi_value(h, l, c, self.cfg.rwi_len)
			result[f"{minutes}m"] = {
				"choppiness": float(np.nan_to_num(ci)),
				"vpt": float(np.nan_to_num(vpt)),
				"vi_plus": float(np.nan_to_num(vi_plus)),
				"vi_minus": float(np.nan_to_num(vi_minus)),
				"rwi_high": float(np.nan_to_num(rwi_h)),
				"rwi_low": float(np.nan_to_num(rwi_l)),
			}
		return result

	def _last_price(self, symbol: str) -> float:
		buf = self.trade_buffers.get(symbol)
		if buf and len(buf) > 0:
			return float(buf[-1][1])
		return 0.0

	async def _enqueue_intent(self, intent: Dict[str, Any]) -> None:
		try:
			self.trade_intents.put_nowait(intent)
		except asyncio.QueueFull:
			logger.warning("trade_intents queue full; dropping intent")

	async def _get_balance_usd(self) -> float:
		try:
			if self.rocket is None:
				return 10000.0
				# Blocking call via thread; expects rocket.get_balance_usd()
				def _fetch():
					return float(self.rocket.get_balance_usd())  # type: ignore[attr-defined]
				return await asyncio.to_thread(_fetch)
		except Exception:
			return 0.0

	async def _ensure_leverage(self, symbol: str, lev: int) -> bool:
		try:
			if self.rocket is None:
				return True
				def _set():
					return self.rocket.set_leverage(symbol, lev)  # type: ignore[attr-defined]
				_ = await asyncio.to_thread(_set)
				return True
		except Exception as e:
			logger.warning(f"set_leverage failed for {symbol}: {e}")
			return False

	def _record_position_sim(self, order: Dict[str, Any]) -> None:
		pos = {
			"symbol": order["symbol"],
			"side": order["side"],
			"qty": order["qty"],
			"entry": order["price"],
			"ts": order["ts"],
		}
		self.open_positions[order["symbol"]] = pos
		logger.info(f"SIM position opened: {pos}")

	def _record_position_live(self, order: Dict[str, Any], resp: Any) -> None:
		pos = {
			"symbol": order["symbol"],
			"side": order["side"],
			"qty": order["qty"],
			"entry": order["price"],
			"ts": order["ts"],
			"order_id": getattr(resp, "order_id", None),
		}
		self.open_positions[order["symbol"]] = pos
		logger.info(f"LIVE position opened: {pos}")

# ==============================================================================
# CLI
# ==============================================================================

async def main() -> None:
	cfg = WhaleHunterConfig.from_env(["BTCUSDT", "ETHUSDT"]) 
	bot = WhaleHunter(cfg)
	await bot.start()
	# simulate trades in offline mode for bootstrapping
	start_ts = int(time.time() * 1000)
	for i in range(400):
		price = 60_000.0 + np.random.randn() * 50.0
		qty = max(0.001, abs(np.random.randn()) * 0.05)
		side = 'Buy' if np.random.rand() > 0.5 else 'Sell'
		ts = start_ts + i * 500
		await bot.on_trade("BTCUSDT", float(price), float(qty), side, ts)
	await asyncio.sleep(2.0)
	ind = bot.indicators("BTCUSDT")
	logger.info(f"Indicators snapshot: {ind}")
	# keep running loops
	while True:
		await asyncio.sleep(60)

if __name__ == "__main__":
	try:
		asyncio.run(main())
	except KeyboardInterrupt:
		logger.info("Shutting down WhaleHunter")