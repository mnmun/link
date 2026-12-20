import time
from collections import defaultdict
from threading import Lock

_fails: dict[str, list[float]] = defaultdict(list)
_lock = Lock()


def _prune(ip: str, now: float, window_seconds: int) -> list[float]:
    bucket = [ts for ts in _fails.get(ip, ()) if now - ts < window_seconds]
    if bucket:
        _fails[ip] = bucket
    else:
        _fails.pop(ip, None)
    return bucket


def is_blocked(*, ip: str, max_attempts: int, window_seconds: int) -> bool:
    now = time.monotonic()
    with _lock:
        return len(_prune(ip, now, window_seconds)) >= max_attempts


def record_failure(*, ip: str, window_seconds: int) -> None:
    now = time.monotonic()
    with _lock:
        bucket = _prune(ip, now, window_seconds)
        bucket.append(now)
        _fails[ip] = bucket


def reset() -> None:
    with _lock:
        _fails.clear()
