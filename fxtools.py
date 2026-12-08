"""Forex calculators and reference data for FX Toolbox. Pure Python (standard library only)."""
import math
import re
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None

UTC = timezone.utc


class ToolError(Exception):
    """Carries a friendly message that is shown to the user."""


CURRENCIES = OrderedDict([
    ("USD", "US Dollar"), ("EUR", "Euro"), ("GBP", "British Pound"), ("JPY", "Japanese Yen"),
    ("CHF", "Swiss Franc"), ("AUD", "Australian Dollar"), ("CAD", "Canadian Dollar"),
    ("NZD", "New Zealand Dollar"), ("CNY", "Chinese Yuan"), ("HKD", "Hong Kong Dollar"),
    ("SGD", "Singapore Dollar"), ("SEK", "Swedish Krona"), ("NOK", "Norwegian Krone"),
    ("DKK", "Danish Krone"), ("PLN", "Polish Zloty"), ("CZK", "Czech Koruna"),
    ("HUF", "Hungarian Forint"), ("TRY", "Turkish Lira"), ("ZAR", "South African Rand"),
    ("MXN", "Mexican Peso"), ("BRL", "Brazilian Real"), ("INR", "Indian Rupee"),
    ("IDR", "Indonesian Rupiah"), ("MYR", "Malaysian Ringgit"), ("THB", "Thai Baht"),
    ("PHP", "Philippine Peso"), ("KRW", "South Korean Won"), ("AED", "UAE Dirham"),
    ("SAR", "Saudi Riyal"), ("ILS", "Israeli Shekel"), ("NGN", "Nigerian Naira"),
    ("GHS", "Ghanaian Cedi"), ("KES", "Kenyan Shilling"), ("EGP", "Egyptian Pound"),
    ("MAD", "Moroccan Dirham"), ("TZS", "Tanzanian Shilling"), ("UGX", "Ugandan Shilling"),
    ("XOF", "West African CFA Franc"), ("ARS", "Argentine Peso"), ("CLP", "Chilean Peso"),
    ("COP", "Colombian Peso"), ("PEN", "Peruvian Sol"), ("VND", "Vietnamese Dong"),
    ("PKR", "Pakistani Rupee"), ("BDT", "Bangladeshi Taka"), ("LKR", "Sri Lankan Rupee"),
    ("RON", "Romanian Leu"), ("RUB", "Russian Ruble"), ("UAH", "Ukrainian Hryvnia"),
])
MAJOR_PAIRS = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "USDCAD", "NZDUSD", "EURGBP", "EURJPY", "GBPJPY"]
TABLE_TARGETS = ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "CAD", "NZD"]

DISCLAIMER = ("Educational tool only - not financial advice and not a trading signal. Forex and CFD trading is high "
              "risk and you can lose money quickly. Only trade with money you can afford to lose, and consider "
              "advice from a licensed professional. Rates here are reference data and may differ from your broker's prices.")


# ---------------------------------------------------------------- parsing helpers
def num(text, name="That value", positive=False):
    t = str(text).strip().lower().replace(",", "").replace("$", "").replace("£", "").replace("€", "")
    mult = 1
    if t.endswith("k"):
        mult, t = 1000, t[:-1]
    elif t.endswith("m"):
        mult, t = 1_000_000, t[:-1]
    try:
        v = float(t) * mult
    except ValueError:
        raise ToolError("'%s' isn't a number. Send a number like 1000 or 2.5" % str(text)[:20])
    if not math.isfinite(v):
        raise ToolError("That number isn't valid.")
    if positive and v <= 0:
        raise ToolError("%s must be greater than zero." % name)
    return v


def parse_ccy(text):
    code = re.sub(r"[^A-Za-z]", "", str(text)).upper()
    if code not in CURRENCIES:
        raise ToolError("I don't know the currency '%s'. Send /currencies to see the codes I support." % str(text)[:10])
    return code


def parse_pair(text):
    t = re.sub(r"[^A-Za-z]", "", str(text)).upper()
    if len(t) != 6:
        raise ToolError("Send a currency pair like EURUSD or EUR/USD.")
    base, quote = parse_ccy(t[:3]), parse_ccy(t[3:])
    if base == quote:
        raise ToolError("A pair needs two different currencies.")
    return base, quote


def parse_leverage(text):
    t = str(text).strip().lower().replace("x", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[:/]\s*(\d+(?:\.\d+)?)", t)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        v = b if a == 1 else (a if b == 1 else None)
    else:
        v = num(t, "Leverage", True)
    if v is None or not 1 <= v <= 3000:
        raise ToolError("Send leverage like 1:100, 100 or 100x (between 1 and 3000).")
    return v


def decimals(*texts):
    d = 0
    for t in texts:
        m = re.search(r"\.(\d+)", str(t))
        if m:
            d = max(d, len(m.group(1)))
    return min(max(d, 2), 6)


def pip_size(quote):
    return 0.01 if quote == "JPY" else 0.0001


def money(x, ccy=""):
    s = "{:,.2f}".format(x) if abs(x) >= 0.005 or x == 0 else "{:.6f}".format(x)
    return (s + " " + ccy).strip()


def fmt_rate(x):
    if x >= 100:
        return "{:,.2f}".format(x)
    if x >= 0.1:
        return "{:,.4f}".format(x)
    return "{:.6f}".format(x)


# ---------------------------------------------------------------- converter / rates
def convert_report(text, rate):
    """rate(a, b) -> units of b per 1 a. Handles '100 usd to ngn eur', 'EURUSD', or just 'USD'."""
    t = text.strip()
    m = re.match(r"^([\d.,]+\s*[kKmM]?)(?![A-Za-z])\s*(.*)$", t)
    amount = None
    rest = t
    if m:
        amount, rest = num(m.group(1), "The amount", True), m.group(2)
    rest = re.sub(r"\b(to|in|into|as)\b", " ", rest, flags=re.I)
    codes = []
    for w in re.findall(r"[A-Za-z]+", rest):
        if len(w) == 6:
            codes += [w[:3], w[3:]]
        elif len(w) == 3:
            codes.append(w)
        else:
            raise ToolError("I didn't understand '%s'. Try: 100 usd to ngn" % w[:12])
    codes = [parse_ccy(c) for c in codes]
    if not codes:
        raise ToolError("Send a conversion like:\n100 usd to ngn\n50 eur to gbp jpy\nEURUSD  (a pair rate)\nUSD  (rates for one currency)")
    if amount is None and len(codes) == 1:
        base = codes[0]
        lines = ["1 %s =" % base]
        lines += ["%s %s" % (fmt_rate(rate(base, c)), c) for c in TABLE_TARGETS if c != base]
        return "\n".join(lines)
    if amount is None:
        a, b = codes[0], codes[1]
        return "1 %s = %s %s\n1 %s = %s %s" % (a, fmt_rate(rate(a, b)), b, b, fmt_rate(rate(b, a)), a)
    if len(codes) < 2:
        raise ToolError("Which currency should I convert to? Example: %s usd to ngn" % t.split()[0])
    src, targets = codes[0], [c for c in codes[1:] if c != codes[0]]
    if not targets:
        raise ToolError("Pick a different currency to convert to.")
    lines = []
    for c in targets[:8]:
        r = rate(src, c)
        lines.append("%s %s = %s %s   (1 %s = %s %s)" % (money(amount).replace(".00", "") if amount == int(amount) else money(amount),
                                                           src, money(amount * r), c, src, fmt_rate(r), c))
    return "\n".join(lines)


# ---------------------------------------------------------------- calculators
def pip_calc(v, rate):
    base, quote = parse_pair(v["pair"])
    lots = num(v["lots"], "Lot size", True)
    acc = parse_ccy(v["account"])
    ps = pip_size(quote)
    units = lots * 100000
    in_quote = ps * units
    r = rate(quote, acc)
    value = in_quote * r
    lines = [
        "Pair: %s/%s" % (base, quote),
        "Lot size: %s (%s units)" % (("%g" % lots), "{:,.0f}".format(units)),
        "Pip size: %s" % ("0.01" if ps == 0.01 else "0.0001"),
        "",
        "1 pip = %s" % money(value, acc),
        "Per mini lot (0.10): %s" % money(value / lots * 0.10, acc),
        "Per micro lot (0.01): %s" % money(value / lots * 0.01, acc),
    ]
    if quote != acc:
        lines += ["", "(Converted from %s at the latest daily rate: 1 %s = %s %s)" % (quote, quote, fmt_rate(r), acc)]
    return "\n".join(lines)


def size_calc(v, rate):
    balance = num(v["balance"], "Account balance", True)
    risk_pct = num(v["risk"], "Risk %", True)
    stop = num(v["stop"], "Stop-loss", True)
    if risk_pct > 100:
        raise ToolError("Risk % can't be more than 100.")
    base, quote = parse_pair(v["pair"])
    acc = parse_ccy(v["account"])
    per_lot = pip_size(quote) * 100000 * rate(quote, acc)
    risk_amount = balance * risk_pct / 100
    raw = risk_amount / (stop * per_lot)
    lots = math.floor(raw * 100 + 1e-9) / 100
    lines = [
        "Pair: %s/%s" % (base, quote),
        "Account: %s  |  Risk: %s%% = %s" % (money(balance, acc), ("%g" % risk_pct), money(risk_amount, acc)),
        "Stop-loss: %g pips" % stop,
        "1 pip (1 lot) = %s" % money(per_lot, acc),
        "",
    ]
    if lots < 0.01:
        lines += ["Position size: %.4f lots - below the usual 0.01 lot minimum." % raw,
                  "Use a smaller stop-loss, a smaller risk, or a larger balance."]
    else:
        actual = lots * stop * per_lot
        lines += ["Position size: %.2f lots (%s units)" % (lots, "{:,.0f}".format(lots * 100000)),
                  "Actual risk at that size: %s" % money(actual, acc)]
    if risk_pct > 5:
        lines += ["", "Note: risking a large share of your account on one trade can lead to deep drawdowns."]
    return "\n".join(lines)


def margin_calc(v, rate):
    base, quote = parse_pair(v["pair"])
    lots = num(v["lots"], "Lot size", True)
    lev = parse_leverage(v["leverage"])
    acc = parse_ccy(v["account"])
    notional = lots * 100000 * rate(base, acc)
    return "\n".join([
        "Pair: %s/%s  |  %g lots  |  Leverage 1:%g" % (base, quote, lots, lev),
        "Position value: %s" % money(notional, acc),
        "",
        "Margin required: %s" % money(notional / lev, acc),
        "",
        "Margin is only a deposit - losses can exceed it. Brokers also set their own margin-call and stop-out levels.",
    ])


def pl_calc(v, rate):
    base, quote = parse_pair(v["pair"])
    lots = num(v["lots"], "Lot size", True)
    entry, exit_ = num(v["entry"], "Entry price", True), num(v["exit"], "Exit price", True)
    acc = parse_ccy(v["account"])
    sign = 1 if v["direction"] == "buy" else -1
    ps = pip_size(quote)
    pips = sign * (exit_ - entry) / ps
    pl_quote = sign * (exit_ - entry) * lots * 100000
    pl_acc = pl_quote * rate(quote, acc)
    d = decimals(v["entry"], v["exit"])
    word = "Profit" if pl_acc > 0 else ("Loss" if pl_acc < 0 else "Break-even")
    lines = [
        "%s %g lots %s/%s" % (v["direction"].upper(), lots, base, quote),
        "Entry %s  ->  Exit %s" % (("%.*f" % (d, entry)), ("%.*f" % (d, exit_))),
        "",
        "Result: %+.1f pips" % pips,
        "%s: %s" % (word, money(abs(pl_acc), acc)),
    ]
    if quote != acc:
        lines += ["", "(Converted from %s at the latest daily rate.)" % quote]
    return "\n".join(lines)


def rr_calc(v, rate=None):
    entry, stop, target = (num(v[k], k.title() + " price", True) for k in ("entry", "stop", "target"))
    if stop < entry < target:
        side = "Long (buy)"
    elif target < entry < stop:
        side = "Short (sell)"
    else:
        raise ToolError("For a buy: stop < entry < target. For a sell: target < entry < stop.")
    risk, reward = abs(entry - stop), abs(target - entry)
    rr = reward / risk
    d = decimals(v["entry"], v["stop"], v["target"])
    lines = [
        "%s trade" % side,
        "Risk: %.*f  |  Reward: %.*f" % (d, risk, d, reward),
        "Risk/Reward = 1 : %.2f" % rr,
        "Break-even win rate: %.1f%%" % (100 / (1 + rr)),
        "",
        "Expectancy per trade (in multiples of the amount risked):",
    ]
    for win in (30, 40, 50, 60):
        e = win / 100 * rr - (1 - win / 100)
        lines.append("  %d%% wins -> %+.2fR" % (win, e))
    lines += ["", "Expectancy ignores spreads, commissions and slippage."]
    return "\n".join(lines)


def pivot_calc(v, rate=None):
    h, l, c = num(v["high"], "High", True), num(v["low"], "Low", True), num(v["close"], "Close", True)
    if h < l:
        raise ToolError("The high must be above the low.")
    d = decimals(v["high"], v["low"], v["close"])
    p = (h + l + c) / 3
    rng = h - l
    classic = [("R3", h + 2 * (p - l)), ("R2", p + rng), ("R1", 2 * p - l), ("PP", p), ("S1", 2 * p - h),
               ("S2", p - rng), ("S3", l - 2 * (h - p))]
    fib = [("R3", p + rng), ("R2", p + 0.618 * rng), ("R1", p + 0.382 * rng), ("PP", p),
           ("S1", p - 0.382 * rng), ("S2", p - 0.618 * rng), ("S3", p - rng)]
    lines = ["Classic pivot points"] + ["  %-3s %.*f" % (n, d, x) for n, x in classic]
    lines += ["", "Fibonacci pivot points"] + ["  %-3s %.*f" % (n, d, x) for n, x in fib]
    lines += ["", "Use the previous period's high, low and close."]
    return "\n".join(lines)


def fib_calc(v, rate=None):
    h, l = num(v["high"], "High", True), num(v["low"], "Low", True)
    if h <= l:
        raise ToolError("The swing high must be above the swing low.")
    d = decimals(v["high"], v["low"])
    rng = h - l
    up = v["trend"] == "up"
    lines = ["%s: low %.*f -> high %.*f" % ("Uptrend" if up else "Downtrend", d, l, d, h), "", "Retracements"]
    for r in (0, 0.236, 0.382, 0.5, 0.618, 0.786, 1):
        price = h - rng * r if up else l + rng * r
        lines.append("  %5.1f%%  %.*f" % (r * 100, d, price))
    lines += ["", "Extensions"]
    for e in (1.272, 1.618, 2.618):
        price = l + rng * e if up else h - rng * e
        lines.append("  %5.1f%%  %.*f" % (e * 100, d, price))
    return "\n".join(lines)


def spread_calc(v, rate):
    base, quote = parse_pair(v["pair"])
    spread = num(v["spread"], "Spread", True)
    lots = num(v["lots"], "Lot size", True)
    acc = parse_ccy(v["account"])
    per_pip = pip_size(quote) * lots * 100000 * rate(quote, acc)
    return "\n".join([
        "%s/%s  |  spread %g pips  |  %g lots" % (base, quote, spread, lots),
        "",
        "Spread cost to open the trade: %s" % money(spread * per_pip, acc),
        "(1 pip = %s at this size)" % money(per_pip, acc),
        "",
        "You start every trade this far from break-even.",
    ])


def drawdown_calc(v, rate=None):
    loss = num(v["loss"], "Loss %", True)
    if loss >= 100:
        raise ToolError("Enter a loss below 100%.")
    need = loss / (100 - loss) * 100
    lines = ["After a %g%% loss you need a %.1f%% gain to get back to break-even." % (loss, need), "", "Loss  ->  Gain needed"]
    for x in (5, 10, 20, 30, 40, 50, 60, 70, 80, 90):
        lines.append("%3d%%  ->  %.1f%%" % (x, x / (100 - x) * 100))
    lines += ["", "Losses are harder to recover than they look - this is why many traders cap their risk per trade."]
    return "\n".join(lines)


# ---------------------------------------------------------------- guided forms
CHOICES = {
    "dir": [("📈 Buy", "buy"), ("📉 Sell", "sell")],
    "trend": [("⬆️ Uptrend", "up"), ("⬇️ Downtrend", "down")],
}


def parse_field(kind, text):
    t = str(text).strip()
    if kind == "pair":
        base, quote = parse_pair(t)
        return base + quote
    if kind == "ccy":
        return parse_ccy(t)
    if kind == "lev":
        parse_leverage(t)
        return t
    if kind == "dir":
        low = t.lower()
        if low in ("buy", "long", "b"):
            return "buy"
        if low in ("sell", "short", "s"):
            return "sell"
        raise ToolError("Choose Buy or Sell.")
    if kind == "trend":
        low = t.lower()
        if low in ("up", "uptrend", "bull", "bullish"):
            return "up"
        if low in ("down", "downtrend", "bear", "bearish"):
            return "down"
        raise ToolError("Choose Uptrend or Downtrend.")
    num(t, "That value", positive=(kind != "num"))
    return t


# key -> form. fields: (key, prompt, kind, default). One-line example is shown to users.
FORMS = OrderedDict([
    ("pip", {"icon": "🎯", "short": "Pip Value", "full": "Pip Value Calculator", "run": pip_calc,
             "about": "Find out what one pip is worth for a pair and lot size.",
             "example": "EURUSD 1 USD",
             "fields": [("pair", "Which pair? (for example EURUSD)", "pair", None),
                        ("lots", "Lot size? (1 = standard, 0.1 = mini, 0.01 = micro)", "pos", "1"),
                        ("account", "Your account currency?", "ccy", "USD")]}),
    ("size", {"icon": "⚖️", "short": "Position Size", "full": "Position Size Calculator", "run": size_calc,
              "about": "Work out the lot size for a given risk, so a stop-out costs a set % of your account.",
              "example": "10000 1 50 EURUSD USD",
              "fields": [("balance", "Account balance? (for example 10000)", "pos", None),
                         ("risk", "How much to risk per trade, in %? (for example 1)", "pos", None),
                         ("stop", "Stop-loss distance in pips? (for example 50)", "pos", None),
                         ("pair", "Which pair? (for example EURUSD)", "pair", None),
                         ("account", "Your account currency?", "ccy", "USD")]}),
    ("margin", {"icon": "🧾", "short": "Margin", "full": "Margin Calculator", "run": margin_calc,
                "about": "See the margin needed to open a position at your leverage.",
                "example": "EURUSD 1 1:100 USD",
                "fields": [("pair", "Which pair? (for example EURUSD)", "pair", None),
                           ("lots", "Lot size?", "pos", "1"),
                           ("leverage", "Leverage? (for example 1:100 or 100)", "lev", "1:100"),
                           ("account", "Your account currency?", "ccy", "USD")]}),
    ("pl", {"icon": "💰", "short": "Profit / Loss", "full": "Profit / Loss Calculator", "run": pl_calc,
            "about": "Calculate pips and profit or loss for a trade.",
            "example": "EURUSD buy 1 1.0800 1.0850 USD",
            "fields": [("pair", "Which pair? (for example EURUSD)", "pair", None),
                       ("direction", "Buy or sell?", "dir", None),
                       ("lots", "Lot size?", "pos", "1"),
                       ("entry", "Entry price?", "pos", None),
                       ("exit", "Exit price?", "pos", None),
                       ("account", "Your account currency?", "ccy", "USD")]}),
    ("rr", {"icon": "🛡", "short": "Risk / Reward", "full": "Risk / Reward Calculator", "run": rr_calc,
            "about": "Get the risk/reward ratio and the win rate you need to break even.",
            "example": "1.1000 1.0950 1.1100",
            "fields": [("entry", "Entry price?", "pos", None),
                       ("stop", "Stop-loss price?", "pos", None),
                       ("target", "Take-profit price?", "pos", None)]}),
    ("pivot", {"icon": "📍", "short": "Pivot Points", "full": "Pivot Point Calculator", "run": pivot_calc,
               "about": "Classic and Fibonacci pivot levels from the previous high, low and close.",
               "example": "1.1000 1.0900 1.0950",
               "fields": [("high", "Previous high?", "pos", None),
                          ("low", "Previous low?", "pos", None),
                          ("close", "Previous close?", "pos", None)]}),
    ("fib", {"icon": "🌀", "short": "Fibonacci", "full": "Fibonacci Levels", "run": fib_calc,
             "about": "Fibonacci retracement and extension levels for a swing.",
             "example": "1.2000 1.0000 up",
             "fields": [("high", "Swing high?", "pos", None),
                        ("low", "Swing low?", "pos", None),
                        ("trend", "Was the move up or down?", "trend", None)]}),
    ("spread", {"icon": "💸", "short": "Spread Cost", "full": "Spread Cost Calculator", "run": spread_calc,
                "about": "See what the spread costs you on a trade.",
                "example": "EURUSD 1.2 1 USD",
                "fields": [("pair", "Which pair? (for example EURUSD)", "pair", None),
                           ("spread", "Spread in pips? (for example 1.2)", "pos", None),
                           ("lots", "Lot size?", "pos", "1"),
                           ("account", "Your account currency?", "ccy", "USD")]}),
    ("drawdown", {"icon": "📉", "short": "Drawdown", "full": "Drawdown Recovery Calculator", "run": drawdown_calc,
                  "about": "See the gain needed to recover from a loss.",
                  "example": "20",
                  "fields": [("loss", "How much have you lost, in %? (for example 20)", "pos", None)]}),
])


def parse_oneline(fields, text):
    """Fill every field from one message. Returns a dict, or None if it doesn't fit exactly."""
    toks = text.split()
    vals, i = {}, 0
    for key, _prompt, kind, default in fields:
        if i >= len(toks):
            if default is None:
                return None
            vals[key] = default
            continue
        tok = toks[i]
        if kind == "pair" and re.fullmatch(r"[A-Za-z]{3}", tok) and i + 1 < len(toks) \
                and re.fullmatch(r"[A-Za-z]{3}", toks[i + 1]):
            tok += toks[i + 1]
            i += 1
        vals[key] = parse_field(kind, tok)
        i += 1
    return vals if i == len(toks) else None


# ---------------------------------------------------------------- market sessions
SESSIONS = [
    ("🇦🇺 Sydney", "Australia/Sydney", 8, 17, (22, 7)),
    ("🇯🇵 Tokyo", "Asia/Tokyo", 9, 18, (0, 9)),
    ("🇬🇧 London", "Europe/London", 8, 17, (8, 17)),
    ("🇺🇸 New York", "America/New_York", 8, 17, (13, 22)),
]


def _zone(name):
    if ZoneInfo is None:
        return None
    try:
        return ZoneInfo(name)
    except Exception:
        return None


def parse_tz(text):
    """Return (tzinfo, label) from '+1', 'UTC', or a city/zone name."""
    t = text.strip()
    if t.lower() in ("utc", "gmt", "z"):
        return UTC, "UTC"
    m = re.match(r"^(?:utc|gmt)?\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?$", t, re.I)
    if m:
        mins = int(m.group(2)) * 60 + int(m.group(3) or 0)
        if mins > 14 * 60:
            raise ToolError("Time zone offsets go from -14 to +14 hours.")
        mins = mins if m.group(1) == "+" else -mins
        return timezone(timedelta(minutes=mins)), "UTC%s%02d:%02d" % ("+" if mins >= 0 else "-", abs(mins) // 60, abs(mins) % 60)
    if ZoneInfo is not None:
        try:
            from zoneinfo import available_timezones
            lookup = {}
            for z in sorted(available_timezones()):
                lookup.setdefault(z.lower(), z)
                lookup.setdefault(z.split("/")[-1].replace("_", " ").lower(), z)
            name = lookup.get(t.lower().replace("_", " ")) or lookup.get(t.lower())
            if name:
                return ZoneInfo(name), name
        except Exception:
            pass
    raise ToolError("I couldn't find the time zone '%s'. Try a city (Lagos, London) or an offset like +1." % t[:25])


def market_open(now):
    ny = now.astimezone(_zone("America/New_York") or timezone(timedelta(hours=-5)))
    wd, hour = ny.weekday(), ny.hour
    return not (wd == 5 or (wd == 4 and hour >= 17) or (wd == 6 and hour < 17))


def session_open(session, now):
    _, zone, start, end, utc_hours = session
    tz = _zone(zone)
    if not market_open(now):
        return False
    if tz is None:
        s, e = utc_hours
        h = now.astimezone(UTC).hour
        return (s <= h < e) if s < e else (h >= s or h < e)
    return start <= now.astimezone(tz).hour < end


def _fmt_minutes(mins):
    if mins >= 24 * 60:
        return "%dd %dh" % (mins // 1440, (mins % 1440) // 60)
    if mins >= 60:
        return "%dh %02dm" % (mins // 60, mins % 60)
    return "%dm" % mins


def sessions_report(now, user_tz, tz_label):
    now = now.astimezone(UTC).replace(second=0, microsecond=0)
    lines = ["Times shown in %s" % tz_label, ""]
    open_names = []
    for s in SESSIONS:
        name, zone, start, end, _ = s
        is_open = session_open(s, now)
        step, probe, mins = timedelta(minutes=5), now, 0
        while mins < 9 * 24 * 60 and session_open(s, probe) == is_open:
            probe += step
            mins += 5
        tz = _zone(zone)
        if tz is not None:
            local_now = now.astimezone(tz)
            a = datetime(local_now.year, local_now.month, local_now.day, start, tzinfo=tz).astimezone(user_tz)
            b = datetime(local_now.year, local_now.month, local_now.day, end, tzinfo=tz).astimezone(user_tz)
            hours = "%s-%s" % (a.strftime("%H:%M"), b.strftime("%H:%M"))
        else:
            hours = "%02d:00-%02d:00 UTC" % s[4]
        if is_open:
            open_names.append(name.split(" ", 1)[1])
            lines.append("🟢 %s  %s\n     open now, closes in %s" % (name, hours, _fmt_minutes(mins)))
        else:
            lines.append("⚪ %s  %s\n     closed, opens in %s" % (name, hours, _fmt_minutes(mins)))
    lines.append("")
    if not market_open(now):
        lines.append("The forex market is closed for the weekend (it reopens Sunday around 17:00 New York time).")
    elif {"London", "New York"} <= set(open_names):
        lines.append("London and New York overlap right now - usually the busiest period.")
    elif len(open_names) == 2:
        lines.append("Two sessions overlap right now.")
    elif not open_names:
        lines.append("Between the main sessions - activity is usually quieter.")
    lines.append("Session hours follow local business hours, so they shift with daylight saving.")
    return "\n".join(lines)


# ---------------------------------------------------------------- glossary
GLOSSARY = OrderedDict([
    ("Pip", "The standard small price move: 0.0001 for most pairs, 0.01 for pairs quoted in JPY. EUR/USD moving from 1.1000 to 1.1001 is 1 pip."),
    ("Pipette", "A tenth of a pip: the 5th decimal place (3rd for JPY pairs)."),
    ("Lot", "Trade size. A standard lot is 100,000 units of the base currency, a mini lot 10,000 (0.10) and a micro lot 1,000 (0.01)."),
    ("Base / Quote", "In EUR/USD, EUR is the base currency and USD the quote. The price tells you how many USD one EUR costs."),
    ("Bid / Ask", "The bid is the price you can sell at; the ask is the price you can buy at. The ask is slightly higher."),
    ("Spread", "The gap between bid and ask. It is a cost you pay each time you open a trade."),
    ("Leverage", "Borrowed exposure that lets a small deposit control a bigger position. 1:100 means 1 unit controls 100. It magnifies gains and losses equally."),
    ("Margin", "The deposit your broker sets aside to keep a leveraged position open."),
    ("Free margin", "Your equity minus the margin already in use: what is left to open new trades or absorb losses."),
    ("Margin call / Stop-out", "A warning, then automatic closing of positions, when your equity falls too low compared with the margin in use. Levels differ by broker."),
    ("Stop-loss", "An order that closes a trade at a set price to limit the loss. In fast markets it can fill at a worse price (slippage)."),
    ("Take-profit", "An order that closes a trade at a target price to lock in a gain."),
    ("Long / Short", "Long means buying, expecting the price to rise. Short means selling, expecting it to fall."),
    ("Swap (rollover)", "Interest paid or earned for holding a position overnight, based on the interest-rate difference between the two currencies plus broker charges."),
    ("Drawdown", "A fall in account value from a peak to a low point. Bigger drawdowns need bigger gains to recover: a 50% loss needs a 100% gain."),
    ("Risk/Reward ratio", "Potential reward divided by potential risk on a trade. 1:2 means aiming to make twice the amount you risk."),
    ("Slippage", "The difference between the price you expected and the price you got, common in fast markets and around news releases."),
    ("Liquidity", "How easily you can trade without moving the price. Major pairs are the most liquid."),
    ("Volatility", "How much and how fast the price moves. High volatility means bigger swings and more risk."),
    ("Major / Minor / Exotic", "Majors pair the US dollar with another major currency (EUR/USD, USD/JPY). Minors or crosses leave out the dollar (EUR/GBP). Exotics pair a major with an emerging-market currency."),
])
