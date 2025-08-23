import os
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
from functools import wraps

# Third-party connector (must be present in environment)
from bybit_v5_rocket_plus import BybitRocket

# ==============================================================================
# CONFIG & LOGGER
# ==============================================================================

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ==============================================================================
# HELPERS
# ==============================================================================

def retry(max_attempts: int = 3, backoff: float = 0.5):
    """Simple retry decorator with exponential backoff for network operations."""
    def decorator(fn):
        @wraps(fn)
        async def wrapper(*args, **kwargs):
            delay = backoff
            attempt = 0
            while True:
                try:
                    return await fn(*args, **kwargs)
                except Exception as e:
                    attempt += 1
                    if attempt >= max_attempts:
                        logger.error(f"{fn.__name__}: max retry attempts reached. Last error: {e}")
                        raise
                    logger.warning(f"{fn.__name__}: attempt {attempt} failed -> {e}. Retrying in {delay:.1f}s")
                    await asyncio.sleep(delay)
                    delay *= 2
        return wrapper
    return decorator

# ==============================================================================
# NUMBA-OPTIMISED FUNCTIONS (unchanged, preserved)
# ==============================================================================

# ... existing code ...