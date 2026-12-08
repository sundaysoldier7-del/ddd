"""Tool logic for ToolboxBot. Pure Python (standard library only), no Telegram code."""
import ast
import base64
import hashlib
import math
import random
import re
import secrets
import string
import unicodedata
import urllib.parse
import uuid
import zlib
from collections import Counter, OrderedDict
from datetime import date, datetime


class ToolError(Exception):
    """Carries a friendly message that is shown to the user."""


def fmt_num(x, digits=6):
    if isinstance(x, int):
        return str(x)
    if x != x or x in (float("inf"), float("-inf")):
        return str(x)
    if abs(x - round(x)) < 1e-9 and abs(x) < 1e15:
        return str(int(round(x)))
    if (x != 0 and abs(x) < 1e-4) or abs(x) >= 1e15:
        return "%.6g" % x
    return ("%.*f" % (digits, x)).rstrip("0").rstrip(".")


def parse_numbers(text):
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    return [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]


# ---------------------------------------------------------------- text case
CASE_STYLES = OrderedDict([
    ("upper", "UPPERCASE"), ("lower", "lowercase"), ("title", "Title Case"),
    ("sentence", "Sentence case"), ("camel", "camelCase"), ("pascal", "PascalCase"),
    ("snake", "snake_case"), ("kebab", "kebab-case"), ("constant", "CONSTANT_CASE"),
    ("alternate", "aLtErNaTe"), ("swap", "sWAP cASE"),
])


def _split_words(text):
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return re.findall(r"[^\W_]+", spaced)


def convert_case(text, style):
    if style == "upper":
        return text.upper()
    if style == "lower":
        return text.lower()
    if style == "title":
        return re.sub(r"[^\W\d_]+(?:['’][^\W\d_]+)*",
                      lambda m: m.group(0)[:1].upper() + m.group(0)[1:].lower(), text)
    if style == "sentence":
        low = text.lower()
        return re.sub(r"(^\s*|[.!?]\s+|\n\s*)([^\W\d_])",
                      lambda m: m.group(1) + m.group(2).upper(), low)
    if style == "swap":
        return text.swapcase()
    if style == "alternate":
        out, i = [], 0
        for ch in text:
            if ch.isalpha():
                out.append(ch.lower() if i % 2 == 0 else ch.upper())
                i += 1
            else:
                out.append(ch)
        return "".join(out)
    words = _split_words(text)
    if not words:
        return text
    if style == "camel":
        return words[0].lower() + "".join(w.capitalize() for w in words[1:])
    if style == "pascal":
        return "".join(w.capitalize() for w in words)
    if style == "snake":
        return "_".join(w.lower() for w in words)
    if style == "kebab":
        return "-".join(w.lower() for w in words)
    if style == "constant":
        return "_".join(w.upper() for w in words)
    raise ToolError("Unknown style.")


# ---------------------------------------------------------------- counter
def _duration(minutes):
    secs = int(round(minutes * 60))
    if secs < 60:
        return "%d sec" % secs
    return "%d min %d sec" % (secs // 60, secs % 60)


def count_stats(text):
    words_list = re.findall(r"\S+", text)
    words = len(words_list)
    sentences = len([s for s in re.split(r"[.!?]+(?:\s+|$)", text.strip()) if s.strip()])
    paragraphs = len([p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()])
    clean = [re.sub(r"^\W+|\W+$", "", w.lower()) for w in words_list]
    clean = [w for w in clean if w]
    lines = [
        "Characters: %d" % len(text),
        "Characters (no spaces): %d" % len(re.sub(r"\s", "", text)),
        "Words: %d" % words,
        "Unique words: %d" % len(set(clean)),
        "Sentences: %d" % sentences,
        "Paragraphs: %d" % paragraphs,
        "Lines: %d" % (len(text.splitlines()) or 1),
    ]
    if clean:
        lines.append("Average word length: %.1f" % (sum(len(w) for w in clean) / len(clean)))
        lines.append("Longest word: %s" % max(clean, key=len)[:40])
    lines.append("Reading time: %s" % _duration(words / 200.0))
    lines.append("Speaking time: %s" % _duration(words / 130.0))
    common = [(w, c) for w, c in Counter(w for w in clean if len(w) > 2).most_common(5) if c > 1]
    if common:
        lines.append("Most used: " + ", ".join("%s (%d)" % (w, c) for w, c in common))
    return "\n".join(lines)


# ---------------------------------------------------------------- password / uuid
SYMBOLS = "!@#$%^&*()-_=+[]{};:,.?"


def gen_password(length=16, symbols=True, look_alikes=True):
    length = max(4, min(64, int(length)))
    classes = [string.ascii_lowercase, string.ascii_uppercase, string.digits]
    if symbols:
        classes.append(SYMBOLS)
    if not look_alikes:
        classes = ["".join(c for c in cls if c not in "O0Il1|") for cls in classes]
    pool = "".join(classes)
    chars = [secrets.choice(c) for c in classes]
    chars += [secrets.choice(pool) for _ in range(length - len(classes))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars), length * math.log2(len(pool))


def strength_label(bits):
    if bits < 40:
        return "Weak"
    if bits < 60:
        return "Fair"
    if bits < 80:
        return "Good"
    if bits < 100:
        return "Strong"
    return "Very strong"


def gen_uuids(count=1, dashes=True):
    count = max(1, min(20, int(count)))
    ids = [uuid.uuid4() for _ in range(count)]
    return [str(u) if dashes else u.hex for u in ids]


# ---------------------------------------------------------------- lorem ipsum
LOREM = ("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore "
         "et dolore magna aliqua enim ad minim veniam quis nostrud exercitation ullamco laboris nisi aliquip "
         "ex ea commodo consequat duis aute irure in reprehenderit voluptate velit esse cillum eu fugiat nulla "
         "pariatur excepteur sint occaecat cupidatat non proident sunt culpa qui officia deserunt mollit anim "
         "id est laborum").split()
LOREM_START = "Lorem ipsum dolor sit amet, consectetur adipiscing elit"


def _sentence():
    n = random.randint(8, 16)
    words = [random.choice(LOREM) for _ in range(n)]
    if n > 10:
        words[n // 2] += ","
    text = " ".join(words)
    return text[:1].upper() + text[1:] + "."


def gen_lorem(kind="p", n=2):
    if kind == "w":
        n = max(5, min(300, int(n)))
        words = ["lorem", "ipsum", "dolor", "sit", "amet"]
        while len(words) < n:
            words.append(random.choice(LOREM))
        text = " ".join(words[:n])
        return text[:1].upper() + text[1:] + "."
    n = max(1, min(8, int(n)))
    paragraphs = []
    for i in range(n):
        sentences = [_sentence() for _ in range(random.randint(4, 6))]
        if i == 0:
            sentences[0] = LOREM_START + "."
        paragraphs.append(" ".join(sentences))
    return "\n\n".join(paragraphs)


# ---------------------------------------------------------------- encoders
def b64_encode(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def b64_decode(text):
    s = re.sub(r"\s+", "", text).replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    try:
        raw = base64.b64decode(s, validate=True)
    except Exception:
        raise ToolError("That doesn't look like valid Base64.")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError("Decoded successfully, but the result isn't plain text (hex: %s)." % raw[:24].hex())


def url_encode(text):
    return urllib.parse.quote(text, safe="")


def url_decode(text):
    return urllib.parse.unquote_plus(text)


def hash_digests(text):
    data = text.encode("utf-8")
    out = [(name.upper().replace("SHA", "SHA-"), hashlib.new(name, data).hexdigest())
           for name in ("md5", "sha1", "sha256", "sha512")]
    out.append(("CRC32", "%08x" % (zlib.crc32(data) & 0xFFFFFFFF)))
    return out


def reverse_variants(text):
    return [
        ("Characters", text[::-1]),
        ("Word order", " ".join(reversed(text.split()))),
        ("Each word", " ".join(w[::-1] for w in text.split(" "))),
    ]


def text_to_binary(text):
    return " ".join("{:08b}".format(b) for b in text.encode("utf-8"))


def binary_to_text(text):
    bits = re.sub(r"[^01]", "", text)
    if not bits or len(bits) % 8:
        raise ToolError("Binary needs groups of 8 bits (0s and 1s), like: 01001000 01101001")
    raw = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError("Those bits don't decode to valid text.")


MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....",
    "I": "..", "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.",
    "Q": "--.-", "R": ".-.", "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-",
    "5": ".....", "6": "-....", "7": "--...", "8": "---..", "9": "----.", ".": ".-.-.-", ",": "--..--",
    "?": "..--..", "'": ".----.", "!": "-.-.--", "/": "-..-.", "(": "-.--.", ")": "-.--.-", "&": ".-...",
    ":": "---...", ";": "-.-.-.", "=": "-...-", "+": ".-.-.", "-": "-....-", "_": "..--.-",
    '"': ".-..-.", "$": "...-..-", "@": ".--.-.",
}
MORSE_REVERSE = {v: k for k, v in MORSE.items()}


def morse_encode(text):
    words = []
    for word in text.upper().split():
        letters = [MORSE[ch] for ch in word if ch in MORSE]
        if letters:
            words.append(" ".join(letters))
    if not words:
        raise ToolError("I couldn't find any letters or numbers I can write in Morse.")
    return " / ".join(words)


def morse_decode(text):
    t = text.replace("•", ".").replace("·", ".").replace("–", "-").replace("—", "-").replace("−", "-")
    out = []
    for word in re.split(r"\s*/\s*|\s{3,}|\n+", t.strip()):
        letters = []
        for code in word.split():
            if code not in MORSE_REVERSE:
                raise ToolError("I don't recognise this Morse code: %s" % code[:20])
            letters.append(MORSE_REVERSE[code])
        if letters:
            out.append("".join(letters))
    if not out:
        raise ToolError("Send Morse code using dots and dashes, like: ... --- ...")
    return " ".join(out)


# ---------------------------------------------------------------- calculators
def bmi_calc(text):
    t = text.lower().replace(",", ".")
    weight = height = None

    def grab(pattern):
        nonlocal t
        m = re.search(pattern, t)
        if m:
            t = t[:m.start()] + " " + t[m.end():]
        return m

    m = grab(r"(\d+(?:\.\d+)?)\s*(?:kg|kgs|kilograms?|kilos?)\b")
    if m:
        weight = float(m.group(1))
    else:
        m = grab(r"(\d+(?:\.\d+)?)\s*(?:lb|lbs|pounds?)\b")
        if m:
            weight = float(m.group(1)) * 0.45359237
    m = grab(r"(\d+)\s*(?:ft|feet|foot|')\s*(\d+(?:\.\d+)?)?\s*(?:in|inch|inches|\")?")
    if m:
        height = (int(m.group(1)) * 12 + float(m.group(2) or 0)) * 0.0254
    else:
        m = grab(r"(\d+(?:\.\d+)?)\s*cm\b")
        if m:
            height = float(m.group(1)) / 100
        else:
            m = grab(r"(\d+(?:\.\d+)?)\s*(?:m|meters?|metres?)\b")
            if m:
                height = float(m.group(1))
    rest = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", t)]
    if weight is None and rest:
        weight = rest.pop(0)
    if height is None and rest:
        h = rest.pop(0)
        height = h / 100 if h > 3 else h
    if weight is None or height is None:
        raise ToolError("Please send your weight and height, for example:\n70 175\n154 lb 5ft 9in\n68kg 1.72m")
    if not (2 <= weight <= 500) or not (0.5 <= height <= 2.5):
        raise ToolError("Those numbers look out of range. Check your weight and height and try again.")
    bmi = weight / (height * height)
    if bmi < 18.5:
        cat = "Underweight"
    elif bmi < 25:
        cat = "Normal weight"
    elif bmi < 30:
        cat = "Overweight"
    else:
        cat = "Obesity"
    low, high = 18.5 * height * height, 24.9 * height * height
    total_in = height / 0.0254
    return "\n".join([
        "BMI: %.1f - %s" % (bmi, cat),
        "",
        "Weight: %.1f kg (%.1f lb)" % (weight, weight / 0.45359237),
        "Height: %.2f m (%d ft %.0f in)" % (height, total_in // 12, total_in % 12),
        "Healthy range for your height: %.1f-%.1f kg (%.0f-%.0f lb)" % (low, high, low / 0.45359237, high / 0.45359237),
        "",
        "BMI is a general screening number, not a diagnosis. Ask a health professional for personal advice.",
    ])


DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d %B %Y", "%d %b %Y",
                "%B %d %Y", "%b %d %Y", "%d %B, %Y", "%B %d, %Y", "%b %d, %Y"]


def parse_date(text):
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text.strip(), flags=re.I)
    s = re.sub(r"\s+", " ", s)
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ToolError("I couldn't read that date. Try: 1995-08-24 or 24/08/1995 or 24 Aug 1995")


def _clamped_date(year, month, day):
    while month > 12:
        month -= 12
        year += 1
    for d in (day, 30, 29, 28):
        try:
            return date(year, month, min(day, d))
        except ValueError:
            continue
    return date(year, month, 28)


def age_calc(text, today=None):
    today = today or date.today()
    born = parse_date(text)
    if born > today:
        raise ToolError("That date is in the future.")
    if born.year < 1900:
        raise ToolError("Please use a date after 1900.")
    years = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    months = (today.month - born.month - (1 if today.day < born.day else 0)) % 12
    anchor = _clamped_date(born.year + years, born.month + months, born.day)
    days = (today - anchor).days
    total_days = (today - born).days
    nxt = _clamped_date(today.year, born.month, born.day)
    if nxt < today:
        nxt = _clamped_date(today.year + 1, born.month, born.day)
    until = (nxt - today).days
    lines = [
        "Age: %d years, %d months, %d days" % (years, months, days),
        "Born on a %s" % born.strftime("%A"),
        "Days lived: {:,} (about {:,} weeks)".format(total_days, total_days // 7),
    ]
    if until == 0:
        lines.append("🎉 Today is your birthday!")
    else:
        lines.append("Next birthday: %s (in %d days)" % (nxt.strftime("%A, %d %B %Y"), until))
    return "\n".join(lines)


PCT_MODES = OrderedDict([
    ("of", "X% of Y"), ("is", "X is what % of Y"), ("chg", "% change X to Y"),
    ("add", "Increase Y by X%"), ("sub", "Decrease Y by X%"),
])
PCT_HINTS = {
    "of": "Send the percentage, then the total.\nExample: 20 150  (what is 20% of 150)",
    "is": "Send the part, then the total.\nExample: 30 120  (30 is what % of 120)",
    "chg": "Send the old value, then the new value.\nExample: 50 80  (% change from 50 to 80)",
    "add": "Send the percentage, then the amount.\nExample: 15 200  (200 increased by 15%)",
    "sub": "Send the percentage, then the amount.\nExample: 15 200  (200 decreased by 15%)",
}


def percent_calc(mode, text):
    nums = parse_numbers(text)
    if len(nums) != 2:
        raise ToolError("Please send exactly two numbers.\n" + PCT_HINTS[mode])
    x, y = nums
    f = fmt_num
    if mode == "of":
        return "%s%% of %s = %s" % (f(x), f(y), f(x / 100 * y))
    if mode == "is":
        if y == 0:
            raise ToolError("The total can't be zero.")
        return "%s is %s%% of %s" % (f(x), f(x / y * 100), f(y))
    if mode == "chg":
        if x == 0:
            raise ToolError("The old value can't be zero.")
        change = (y - x) / abs(x) * 100
        word = "increase" if change > 0 else ("decrease" if change < 0 else "change")
        return "From %s to %s: %s%% %s\nDifference: %s" % (f(x), f(y), f(abs(change)), word, f(y - x))
    if mode == "add":
        return "%s increased by %s%% = %s\n(+%s)" % (f(y), f(x), f(y * (1 + x / 100)), f(y * x / 100))
    if mode == "sub":
        return "%s decreased by %s%% = %s\n(-%s)" % (f(y), f(x), f(y * (1 - x / 100)), f(y * x / 100))
    raise ToolError("Unknown mode.")


def random_numbers(text):
    nums = parse_numbers(text.replace("-", " ") if re.fullmatch(r"\s*\d+\s*-\s*\d+\s*", text) else text)
    if len(nums) == 1:
        lo, hi, count = 1, int(nums[0]), 1
    elif len(nums) == 2:
        lo, hi, count = int(nums[0]), int(nums[1]), 1
    elif len(nums) == 3:
        lo, hi, count = int(nums[0]), int(nums[1]), int(nums[2])
    else:
        raise ToolError("Send a range like: 1 100\nOr three numbers for several results: 1 49 6")
    if lo > hi:
        lo, hi = hi, lo
    if hi - lo > 10 ** 12:
        raise ToolError("That range is too large.")
    if not 1 <= count <= 20:
        raise ToolError("You can ask for 1 to 20 numbers at a time.")
    return lo, hi, [lo + secrets.randbelow(hi - lo + 1) for _ in range(count)]


def make_slug(text):
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", t.replace("&", " and ")).strip("-")
    if not slug:
        raise ToolError("I couldn't make a slug from that. Slugs need letters or numbers (A-Z, 0-9).")
    return slug, slug.replace("-", "_")


# ---------------------------------------------------------------- safe calculator
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log10,
          "ln": math.log, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil,
          "exp": math.exp}
_CONSTS = {"pi": math.pi, "e": math.e}


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _eval(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp):
        a, b = _eval(node.left), _eval(node.right)
        op = node.op
        if isinstance(op, ast.Add):
            return a + b
        if isinstance(op, ast.Sub):
            return a - b
        if isinstance(op, ast.Mult):
            return a * b
        if isinstance(op, ast.Div):
            return a / b
        if isinstance(op, ast.FloorDiv):
            return a // b
        if isinstance(op, ast.Mod):
            return a % b
        if isinstance(op, ast.Pow):
            if abs(b) > 10000 or (isinstance(a, int) and isinstance(b, int) and b > 0 and a.bit_length() * b > 4000):
                raise ToolError("That number is too large to calculate.")
            return a ** b
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS \
            and not node.keywords and 1 <= len(node.args) <= 2:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ToolError("I can only do numbers, + - * / ^ %, brackets and functions like sqrt(), sin(), log().")


def calculate(text):
    expr = text.strip().rstrip("=").replace("×", "*").replace("÷", "/").replace("^", "**")
    expr = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", expr)  # 1,000 -> 1000 (keeps round(2.5,1) working)
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\d(a-z.])", r"(\1/100)", expr)  # trailing % = percent, else modulo
    if not expr or len(expr) > 200:
        raise ToolError("Send a calculation up to 200 characters, like: 2+3*4")
    try:
        result = _eval(ast.parse(expr, mode="eval").body)
    except ToolError:
        raise
    except ZeroDivisionError:
        raise ToolError("You can't divide by zero.")
    except (SyntaxError, ValueError, OverflowError, TypeError):
        raise ToolError("I couldn't calculate that. Check the expression and try again.\nExample: (12.5 - 2) * 3 ^ 2")
    if isinstance(result, float) and (result != result or result in (float("inf"), float("-inf"))):
        raise ToolError("That has no valid result.")
    return fmt_num(result, 10)


# ---------------------------------------------------------------- unit converter
UNITS = OrderedDict([
    ("Length", {"mm": 0.001, "cm": 0.01, "m": 1, "km": 1000, "in": 0.0254, "ft": 0.3048, "yd": 0.9144, "mi": 1609.344}),
    ("Weight", {"mg": 1e-6, "g": 0.001, "kg": 1, "t": 1000, "oz": 0.028349523125, "lb": 0.45359237, "st": 6.35029318}),
    ("Volume", {"ml": 0.001, "l": 1, "gal": 3.785411784, "qt": 0.946352946, "pt": 0.473176473,
                "cup": 0.2365882365, "floz": 0.0295735295625, "tbsp": 0.01478676478125, "tsp": 0.00492892159375}),
    ("Speed", {"m/s": 1, "km/h": 1 / 3.6, "mph": 0.44704, "knot": 0.5144444444}),
    ("Time", {"s": 1, "min": 60, "h": 3600, "day": 86400, "week": 604800}),
    ("Area", {"m2": 1, "km2": 1e6, "ha": 10000, "acre": 4046.8564224, "ft2": 0.09290304, "mi2": 2589988.110336}),
    ("Data", {"byte": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12}),
    ("Temperature", {"c": None, "f": None, "k": None}),
])
UNIT_ALIASES = {
    "millimeter": "mm", "millimeters": "mm", "millimetre": "mm", "millimetres": "mm",
    "centimeter": "cm", "centimeters": "cm", "centimetre": "cm", "centimetres": "cm",
    "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "kilometer": "km", "kilometers": "km", "kilometre": "km", "kilometres": "km",
    "inch": "in", "inches": "in", "foot": "ft", "feet": "ft", "yard": "yd", "yards": "yd",
    "mile": "mi", "miles": "mi",
    "milligram": "mg", "milligrams": "mg", "gram": "g", "grams": "g", "kilogram": "kg", "kilograms": "kg",
    "kilo": "kg", "kilos": "kg", "tonne": "t", "tonnes": "t", "ounce": "oz", "ounces": "oz",
    "pound": "lb", "pounds": "lb", "lbs": "lb", "stone": "st",
    "milliliter": "ml", "milliliters": "ml", "millilitre": "ml", "millilitres": "ml",
    "liter": "l", "liters": "l", "litre": "l", "litres": "l", "gallon": "gal", "gallons": "gal",
    "quart": "qt", "quarts": "qt", "pint": "pt", "pints": "pt", "cups": "cup",
    "tablespoon": "tbsp", "tablespoons": "tbsp", "teaspoon": "tsp", "teaspoons": "tsp", "fl": "floz",
    "kph": "km/h", "kmh": "km/h", "knots": "knot", "kn": "knot", "mps": "m/s",
    "second": "s", "seconds": "s", "sec": "s", "minute": "min", "minutes": "min", "hour": "h",
    "hours": "h", "hr": "h", "days": "day", "weeks": "week",
    "sqm": "m2", "hectare": "ha", "hectares": "ha", "acres": "acre",
    "bytes": "byte", "b": "byte", "kilobyte": "kb", "kilobytes": "kb", "megabyte": "mb", "megabytes": "mb",
    "gigabyte": "gb", "gigabytes": "gb", "terabyte": "tb", "terabytes": "tb",
    "celsius": "c", "°c": "c", "fahrenheit": "f", "°f": "f", "kelvin": "k",
}
UNIT_INDEX = {}
for _cat, _units in UNITS.items():
    for _u in _units:
        UNIT_INDEX[_u] = (_cat, _u)
for _alias, _canon in UNIT_ALIASES.items():
    UNIT_INDEX[_alias] = UNIT_INDEX[_canon]


def units_help():
    return "\n".join("%s: %s" % (cat, ", ".join(u)) for cat, u in UNITS.items())


def convert_units(text):
    m = re.match(r"^\s*(-?[\d.,]+)\s*([^\d\s][^\s]*?)\s+(?:to|in|into|as|->|=)\s+([^\d\s][^\s]*)\s*$", text.strip(), re.I)
    if not m:
        raise ToolError("Send a conversion like:\n10 km to miles\n5 kg in lb\n100 f to c")
    try:
        value = float(m.group(1).replace(",", ""))
    except ValueError:
        raise ToolError("I couldn't read that number.")
    src = UNIT_INDEX.get(m.group(2).lower())
    dst = UNIT_INDEX.get(m.group(3).lower())
    if not src or not dst:
        bad = m.group(2) if not src else m.group(3)
        raise ToolError("I don't know the unit '%s'. Send /units to see what I support." % bad[:20])
    if src[0] != dst[0]:
        raise ToolError("I can't convert %s to %s - they measure different things." % (src[0].lower(), dst[0].lower()))
    cat = src[0]
    if cat == "Temperature":
        s, d = src[1], dst[1]
        celsius = value if s == "c" else ((value - 32) * 5 / 9 if s == "f" else value - 273.15)
        result = celsius if d == "c" else (celsius * 9 / 5 + 32 if d == "f" else celsius + 273.15)
    else:
        table = UNITS[cat]
        result = value * table[src[1]] / table[dst[1]]
    labels = {"c": "°C", "f": "°F", "k": "K"}
    return "%s %s = %s %s" % (fmt_num(value), labels.get(src[1], src[1]), fmt_num(result), labels.get(dst[1], dst[1]))


# ---------------------------------------------------------------- roman numerals
ROMAN = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
         (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def int_to_roman(n):
    out = ""
    for value, sym in ROMAN:
        while n >= value:
            out += sym
            n -= value
    return out


def roman_convert(text):
    t = text.strip().upper()
    if t.isdigit():
        n = int(t)
        if not 1 <= n <= 3999:
            raise ToolError("Roman numerals cover 1 to 3999.")
        return "%d = %s" % (n, int_to_roman(n))
    if re.fullmatch(r"[IVXLCDM]+", t):
        total = 0
        for i, ch in enumerate(t):
            v = ROMAN_VALUES[ch]
            total += -v if i + 1 < len(t) and ROMAN_VALUES[t[i + 1]] > v else v
        if int_to_roman(total) != t:
            raise ToolError("That isn't a valid Roman numeral.")
        return "%s = %d" % (t, total)
    raise ToolError("Send a number (1-3999) or a Roman numeral like MCMXCIV.")
