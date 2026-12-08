"""Data access for FX Toolbox: daily reference rates + best-effort live price. Standard library only."""
import json
import threading
import time
import urllib.request
from datetime import datetime, timezone

USER_AGENT = "Mozilla/5.0 (compatible; FXToolbox/1.0)"
RATES_URL = "https://open.er-api.com/v6/latest/USD"
PRICE_URL = "https://query1.finance.yahoo.com/v8/finance/chart/%s=X?interval=5m&range=1d"
ATTRIBUTION = '<a href="https://www.exchangerate-api.com">Rates By Exchange Rate API</a>'


class DataError(Exception):
    """Raised when market data can't be loaded."""


_cache = {}
_lock = threading.Lock()


def _get_json(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _cached(key, ttl, loader):
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = loader()
    with _lock:
        _cache[key] = (now, value)
    return value


def usd_table():
    """Daily reference rates (units of each currency per 1 USD) and when they were last updated."""
    def load():
        try:
            data = _get_json(RATES_URL)
        except Exception as e:
            raise DataError("Couldn't load exchange rates (%s)." % type(e).__name__)
        if data.get("result") != "success" or not isinstance(data.get("rates"), dict):
            raise DataError("The exchange-rate service returned an unexpected answer.")
        return {"rates": data["rates"], "updated": data.get("time_last_update_unix")}
    try:
        return _cached("usd", 1800, load)
    except DataError:
        with _lock:  # fall back to an older copy rather than failing
            old = _cache.get("usd")
        if old:
            return old[1]
        raise


def rate(a, b):
    """Units of currency b per 1 unit of currency a."""
    if a == b:
        return 1.0
    table = usd_table()["rates"]
    try:
        return float(table[b]) / float(table[a])
    except (KeyError, ZeroDivisionError, TypeError, ValueError):
        raise DataError("No exchange rate available for %s/%s." % (a, b))


def updated_text():
    ts = usd_table().get("updated")
    if not ts:
        return "recently"
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%d %b %Y %H:%M UTC")


def live_price(pair):
    """Best-effort near-real-time price. Falls back to the daily rate if the price feed is unavailable."""
    base, quote = pair[:3], pair[3:]
    def load():
        data = _get_json(PRICE_URL % pair)
        meta = data["chart"]["result"][0]["meta"]
        price = meta.get("regularMarketPrice")
        if not price:
            raise ValueError("no price")
        return {
            "price": float(price),
            "prev": meta.get("chartPreviousClose") or meta.get("previousClose"),
            "high": meta.get("regularMarketDayHigh"),
            "low": meta.get("regularMarketDayLow"),
            "time": meta.get("regularMarketTime"),
            "source": "feed",
        }
    try:
        return _cached("px:" + pair, 20, load)
    except Exception:
        return {"price": rate(base, quote), "prev": None, "high": None, "low": None,
                "time": usd_table().get("updated"), "source": "daily"}
