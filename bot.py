"""FX Toolbox - a free multi-tool forex bot for Telegram (calculators, converter, prices, sessions, glossary).
Educational tools only: no trade signals, no advice. Python standard library only.
Required environment variable: BOT_TOKEN
"""
import html
import json
import logging
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import fxdata
import fxtools as FX
from fxdata import DataError
from fxtools import ToolError

logging.basicConfig(
    level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(levelname)s %(message)s"
)

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
BOT_NAME = os.environ.get("BOT_NAME", "FX Toolbox")
CONTACT = os.environ.get("CONTACT", "").strip()  # optional, e.g. @yourname - shown in /about

TOOLS = OrderedDict()
TOOLS["converter"] = ("💱", "Converter", "Currency Converter & Rates")
TOOLS["price"] = ("📡", "Live Price", "Live Price Lookup")
for _k, _f in FX.FORMS.items():
    TOOLS[_k] = (_f["icon"], _f["short"], _f["full"])
TOOLS["sessions"] = ("🕒", "Sessions", "Market Sessions")
TOOLS["glossary"] = ("📚", "Glossary", "Forex Glossary")
TOOLS["currencies"] = ("🏷", "Currency Codes", "Currency Codes")

ALIASES = {
    "convert": "converter", "rates": "converter", "rate": "converter", "fx": "converter",
    "pips": "pip", "position": "size", "lots": "size", "profit": "pl", "riskreward": "rr",
    "pivots": "pivot", "fibonacci": "fib", "fibo": "fib", "dd": "drawdown", "hours": "sessions",
    "market": "sessions", "learn": "glossary", "codes": "currencies",
}
TERMS = list(FX.GLOSSARY)
USER_TZ = {}  # user_id -> (tzinfo, label); memory only
DATA_ERROR = "⚠️ I couldn't load market data right now. Please try again in a minute."
FOOTER = "Educational tool - not financial advice."


# =====================================================================
#  TELEGRAM API
# =====================================================================
def api(method, **params):
    req = urllib.request.Request(
        "https://api.telegram.org/bot%s/%s" % (TOKEN, method),
        data=json.dumps(params).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8")).get("result")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        if "message is not modified" not in body:
            logging.error("Telegram error %s on %s: %s", e.code, method, body[:200])
        return None


def esc(text):
    return html.escape(str(text), quote=False)


def btn(text, data):
    return {"text": text, "callback_data": data}


def markup(rows):
    return {"inline_keyboard": rows}


MENU_ROW = [btn("🏠 Menu", "home")]


def send(chat_id, text, reply_markup=None, html_mode=False):
    params = {"chat_id": chat_id, "text": text[:4096], "link_preview_options": {"is_disabled": True}}
    if reply_markup:
        params["reply_markup"] = reply_markup
    if html_mode:
        params["parse_mode"] = "HTML"
    return api("sendMessage", **params)


def edit(chat_id, message_id, text, reply_markup=None):
    params = {"chat_id": chat_id, "message_id": message_id, "text": text[:4096], "parse_mode": "HTML",
              "link_preview_options": {"is_disabled": True}}
    if reply_markup:
        params["reply_markup"] = reply_markup
    return api("editMessageText", **params)


# =====================================================================
#  MENU + TEXTS
# =====================================================================
def menu_markup():
    buttons = [btn("%s %s" % (v[0], v[1]), "t:" + k) for k, v in TOOLS.items()]
    return markup([buttons[i:i + 2] for i in range(0, len(buttons), 2)])


def send_menu(chat_id, text="👇 Pick a tool:"):
    send(chat_id, text, menu_markup())


def welcome_text():
    return ("👋 Welcome to %s!\n\n"
            "A free set of %d forex calculators and tools: converter, live prices, pip value, position size, "
            "margin, profit/loss, risk/reward, pivots, Fibonacci, market sessions and more.\n\n"
            "No sign-up, nothing saved. Educational only - not financial advice.\n\n"
            "👇 Pick a tool:" % (BOT_NAME, len(TOOLS)))


def help_text():
    lines = ["💹 %s - %d free tools\n" % (BOT_NAME, len(TOOLS)), "Open the menu with /menu or use a shortcut:\n"]
    for key, (icon, _, full) in TOOLS.items():
        lines.append("%s %s - /%s" % (icon, full, key))
    lines.append("\nQuick examples:\n/convert 100 usd to eur\n/price EURUSD\n/pip EURUSD 1 USD\n"
                 "/size 10000 1 50 EURUSD USD\n/sessions Lagos\n\nOther commands: /disclaimer /privacy /about /cancel")
    return "\n".join(lines)


PRIVACY_TEXT = (
    "🔒 Privacy\n\n"
    "• I only use what you send to work out the answer, then forget it.\n"
    "• Nothing is saved to a database. No accounts, no analytics, nothing sold or shared.\n"
    "• Your time zone and the tool you're using are kept in memory only and disappear when the bot restarts.\n"
    "• I don't write your messages to my logs.\n"
    "• To get exchange rates and prices I ask public data services for currency codes only - never your messages "
    "or your identity.\n"
    "• Telegram stores your chat as usual. Please never send account numbers, passwords or other secrets to any bot."
)


# =====================================================================
#  STATE
# =====================================================================
STATE = {}  # user_id -> {"tool": key, "i": step index, "vals": {...}}


def fresh_state(uid, key):
    STATE[uid] = {"tool": key, "i": 0, "vals": {}}
    return STATE[uid]


# =====================================================================
#  GUIDED FORMS (the calculators)
# =====================================================================
def form_intro(key):
    f = FX.FORMS[key]
    return ("<b>%s %s</b>\n%s\n\n⚡ Quick way: send everything in one message, like\n<code>%s</code>\n\n"
            "Or answer step by step 👇" % (f["icon"], esc(f["full"]), esc(f["about"]), esc(f["example"])))


def ask_step(chat_id, key, i, intro=False):
    fields = FX.FORMS[key]["fields"]
    _fkey, prompt, kind, default = fields[i]
    text = "<b>Step %d of %d</b>\n%s" % (i + 1, len(fields), esc(prompt))
    if intro:
        text = form_intro(key) + "\n\n" + text
    rows = []
    if kind in FX.CHOICES:
        rows.append([btn(label, "fv:" + val) for label, val in FX.CHOICES[kind]])
    elif kind == "pair":
        rows.append([btn(p, "fv:" + p) for p in ("EURUSD", "GBPUSD", "USDJPY")])
    elif kind == "ccy":
        rows.append([btn(("✅ " if c == default else "") + c, "fv:" + c) for c in ("USD", "EUR", "GBP", "JPY")])
    elif default is not None:
        rows.append([btn("Use %s" % default, "fv:" + default)])
    rows.append(MENU_ROW)
    send(chat_id, text, markup(rows), True)


def open_form(chat_id, uid, key):
    fresh_state(uid, key)
    ask_step(chat_id, key, 0, intro=True)


def run_form(chat_id, uid, key, vals):
    fresh_state(uid, key)
    form = FX.FORMS[key]
    try:
        body = form["run"](vals, fxdata.rate)
    except ToolError as e:
        send(chat_id, "⚠️ %s" % e, markup([[btn("🔁 Try again", "t:" + key)], MENU_ROW]))
        return
    except DataError as e:
        logging.warning("Data error in %s: %s", key, e)
        send(chat_id, DATA_ERROR, markup([[btn("🔁 Try again", "t:" + key)], MENU_ROW]))
        return
    send(chat_id, "<b>%s %s</b>\n<pre>%s</pre>\n<i>%s</i>" % (form["icon"], esc(form["full"]), esc(body), FOOTER),
         markup([[btn("🔁 Calculate again", "t:" + key)], MENU_ROW]), True)


def form_text(chat_id, uid, text):
    st = STATE[uid]
    key = st["tool"]
    fields = FX.FORMS[key]["fields"]
    if st["i"] == 0 and len(text.split()) > 1:
        vals = FX.parse_oneline(fields, text)
        if vals is None:
            send(chat_id, "That doesn't match the quick format. Example:\n%s\n\nOr send just the first value and I'll "
                          "guide you: %s" % (FX.FORMS[key]["example"], fields[0][1]), markup([MENU_ROW]))
            return
        run_form(chat_id, uid, key, vals)
        return
    form_value(chat_id, uid, text)


def form_value(chat_id, uid, text):
    st = STATE.get(uid)
    if not st or st["tool"] not in FX.FORMS:
        return
    key = st["tool"]
    fields = FX.FORMS[key]["fields"]
    fkey, _prompt, kind, default = fields[st["i"]]
    if text.strip() in ("-", "") and default is not None:
        value = default
    else:
        value = FX.parse_field(kind, text)
    st["vals"][fkey] = value
    st["i"] += 1
    if st["i"] >= len(fields):
        run_form(chat_id, uid, key, dict(st["vals"]))
    else:
        ask_step(chat_id, key, st["i"])


# =====================================================================
#  OTHER TOOLS
# =====================================================================
CONVERTER_INTRO = ("<b>💱 Currency Converter &amp; Rates</b>\n\nSend a conversion, for example:\n"
                   "<code>100 usd to ngn</code>\n<code>50 eur to gbp jpy</code>\n<code>EURUSD</code> (a pair rate)\n"
                   "<code>USD</code> (rates for one currency)\n\nOr tap a quick example 👇")


def converter_buttons():
    return markup([[btn("USD rates", "cv:USD"), btn("EUR/USD", "cv:EURUSD"), btn("GBP/USD", "cv:GBPUSD")],
                   [btn("100 USD → EUR", "cv:100 usd to eur"), btn("1000 EUR → GBP", "cv:1000 eur to gbp")], MENU_ROW])


def do_convert(chat_id, text):
    body = FX.convert_report(text, fxdata.rate)
    send(chat_id, "<b>💱 Conversion</b>\n<pre>%s</pre>\n<i>Daily reference rates, updated %s.</i> %s\n<i>%s</i>" %
         (esc(body), esc(fxdata.updated_text()), fxdata.ATTRIBUTION, FOOTER), converter_buttons(), True)


def price_buttons():
    pairs = FX.MAJOR_PAIRS
    rows = [[btn(p[:3] + "/" + p[3:], "pr:" + p) for p in pairs[i:i + 3]] for i in range(0, len(pairs), 3)]
    rows.append(MENU_ROW)
    return markup(rows)


def price_text(pair):
    base, quote = FX.parse_pair(pair)
    pair = base + quote
    d = fxdata.live_price(pair)
    dec = 3 if quote == "JPY" else 5
    lines = ["📡 <b>%s/%s</b>" % (base, quote), "<code>%.*f</code>" % (dec, d["price"])]
    if d["source"] == "feed":
        if d.get("prev"):
            chg = (d["price"] - d["prev"]) / d["prev"] * 100
            lines.append("Change today: %+.2f%%  (previous close %.*f)" % (chg, dec, d["prev"]))
        if d.get("high") and d.get("low"):
            lines.append("Day range: %.*f - %.*f" % (dec, d["low"], dec, d["high"]))
        when = ""
        if d.get("time"):
            ts = datetime.fromtimestamp(int(d["time"]), timezone.utc)
            when = "As of %s" % ts.strftime("%d %b %H:%M UTC")
            if time.time() - int(d["time"]) > 3 * 3600:
                when += " (last quote - the market may be closed)"
        if when:
            lines.append(when)
        lines.append("<i>Free public data feed - may be delayed. Not for trading decisions.</i>")
    else:
        lines.append("Daily reference rate (the live price feed is unavailable right now).")
        lines.append("<i>Updated %s. Not for trading decisions.</i>" % esc(fxdata.updated_text()))
    return "\n".join(lines)


PRICE_INTRO = "<b>📡 Live Price Lookup</b>\n\nTap a pair, or send any pair like <code>EURNGN</code>."


def show_sessions(chat_id, uid):
    tz, label = USER_TZ.get(uid, (FX.UTC, "UTC"))
    body = FX.sessions_report(datetime.now(timezone.utc), tz, label)
    send(chat_id, "<b>🕒 Market Sessions</b>\n<pre>%s</pre>\n<i>Send your city or UTC offset (like Lagos or +1) to "
                  "see times in your time zone.</i>" % esc(body),
         markup([[btn("🔄 Refresh", "ss")], MENU_ROW]), True)


def glossary_list(matches=None):
    idxs = matches if matches is not None else range(len(TERMS))
    buttons = [btn(TERMS[i], "gl:%d" % i) for i in idxs]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append(MENU_ROW)
    return markup(rows)


def glossary_term(i):
    term = TERMS[i]
    return "<b>📚 %s</b>\n\n%s" % (esc(term), esc(FX.GLOSSARY[term])), markup([[btn("⬅️ All terms", "gl:list")], MENU_ROW])


def glossary_search(chat_id, query):
    q = query.strip().lower()
    hits = [i for i, t in enumerate(TERMS) if q in t.lower() or q in FX.GLOSSARY[t].lower()]
    exact = [i for i in hits if q in TERMS[i].lower()]
    if len(exact) == 1 or len(hits) == 1:
        text, kb = glossary_term((exact or hits)[0])
        send(chat_id, text, kb, True)
    elif hits:
        send(chat_id, "I found %d matching terms:" % len(hits), glossary_list(hits))
    else:
        send(chat_id, "I couldn't find '%s'. Pick a term:" % query[:30], glossary_list())


def currencies_list(chat_id, query=""):
    q = query.strip().lower()
    items = [(c, n) for c, n in FX.CURRENCIES.items() if not q or q in c.lower() or q in n.lower()]
    if not items:
        send(chat_id, "I couldn't find a currency matching '%s'." % query[:30], markup([MENU_ROW]))
        return
    body = "\n".join("%s  %s" % (c, n) for c, n in items)
    send(chat_id, "<b>🏷 Currency Codes</b>\n<pre>%s</pre>\n<i>Send a name or code to search, like naira or ngn.</i>" % esc(body),
         markup([MENU_ROW]), True)


# =====================================================================
#  OPENING TOOLS + TEXT INPUT
# =====================================================================
def open_tool(chat_id, uid, key):
    fresh_state(uid, key)
    if key in FX.FORMS:
        ask_step(chat_id, key, 0, intro=True)
    elif key == "converter":
        send(chat_id, CONVERTER_INTRO, converter_buttons(), True)
    elif key == "price":
        send(chat_id, PRICE_INTRO, price_buttons(), True)
    elif key == "sessions":
        show_sessions(chat_id, uid)
    elif key == "glossary":
        send(chat_id, "📚 Forex glossary - tap a term, or send a word to search:", glossary_list())
    elif key == "currencies":
        currencies_list(chat_id)


def process_text(chat_id, uid, text):
    st = STATE.get(uid)
    if not st:
        send_menu(chat_id)
        return
    key = st["tool"]
    try:
        if key in FX.FORMS:
            form_text(chat_id, uid, text)
        elif key == "converter":
            do_convert(chat_id, text)
        elif key == "price":
            send(chat_id, price_text(text), markup([[btn("🔄 Refresh", "pr:" + FX.parse_pair(text)[0] + FX.parse_pair(text)[1])],
                                                  MENU_ROW]), True)
        elif key == "sessions":
            USER_TZ[uid] = FX.parse_tz(text)
            show_sessions(chat_id, uid)
        elif key == "glossary":
            glossary_search(chat_id, text)
        elif key == "currencies":
            currencies_list(chat_id, text)
    except ToolError as e:
        send(chat_id, "⚠️ %s" % e, markup([MENU_ROW]))
    except DataError as e:
        logging.warning("Data error in %s: %s", key, e)
        send(chat_id, DATA_ERROR, markup([MENU_ROW]))
    except Exception:
        logging.exception("Tool %s failed", key)
        send(chat_id, "⚠️ Something went wrong with that one. Please try again.", markup([MENU_ROW]))


# =====================================================================
#  COMMANDS + CALLBACKS
# =====================================================================
def on_command(chat_id, uid, cmd, arg):
    if cmd in ("start", "menu"):
        STATE.pop(uid, None)
        send(chat_id, welcome_text() if cmd == "start" else "👇 Pick a tool:", menu_markup())
    elif cmd in ("help", "tools"):
        send(chat_id, help_text(), menu_markup())
    elif cmd == "disclaimer":
        send(chat_id, "⚠️ Disclaimer\n\n" + FX.DISCLAIMER, markup([MENU_ROW]))
    elif cmd == "privacy":
        send(chat_id, PRIVACY_TEXT, markup([MENU_ROW]))
    elif cmd == "about":
        text = "%s - a free set of %d forex calculators and tools. Educational only, no signals, no sign-up, nothing saved." % (BOT_NAME, len(TOOLS))
        if CONTACT:
            text += "\nContact: %s" % CONTACT
        send(chat_id, text, markup([MENU_ROW]))
    elif cmd == "cancel":
        STATE.pop(uid, None)
        send(chat_id, "Okay, cancelled. 👇 Pick a tool:", menu_markup())
    else:
        key = ALIASES.get(cmd, cmd)
        if key not in TOOLS:
            return
        if not arg:
            open_tool(chat_id, uid, key)
            return
        fresh_state(uid, key)
        if key in FX.FORMS:
            try:
                vals = FX.parse_oneline(FX.FORMS[key]["fields"], arg)
            except ToolError as e:
                send(chat_id, "⚠️ %s" % e, markup([[btn("🔁 Start over", "t:" + key)], MENU_ROW]))
                return
            if vals is None:
                send(chat_id, "I need all the values in one message, like:\n/%s %s\n\nOr just send /%s and I'll "
                              "guide you step by step." % (key, FX.FORMS[key]["example"], key), markup([MENU_ROW]))
            else:
                run_form(chat_id, uid, key, vals)
        else:
            process_text(chat_id, uid, arg)


def on_callback(cb):
    api("answerCallbackQuery", callback_query_id=cb["id"])
    data = cb.get("data", "")
    message = cb.get("message")
    if not message:
        return
    chat_id = message["chat"]["id"]
    mid = message["message_id"]
    uid = cb["from"]["id"]
    kind, _, arg = data.partition(":")

    try:
        if data == "home":
            STATE.pop(uid, None)
            send_menu(chat_id)
        elif kind == "t" and arg in TOOLS:
            open_tool(chat_id, uid, arg)
        elif kind == "fv" and arg:
            form_value(chat_id, uid, arg)
        elif kind == "cv" and arg:
            fresh_state(uid, "converter")
            do_convert(chat_id, arg)
        elif kind == "pr" and arg:
            edit(chat_id, mid, price_text(arg), price_buttons())
        elif data == "ss":
            show_sessions(chat_id, uid)
        elif kind == "gl":
            if arg == "list":
                edit(chat_id, mid, "📚 Forex glossary - tap a term, or send a word to search:", glossary_list())
            elif arg.isdigit() and int(arg) < len(TERMS):
                text, kb = glossary_term(int(arg))
                edit(chat_id, mid, text, kb)
    except ToolError as e:
        send(chat_id, "⚠️ %s" % e, markup([MENU_ROW]))
    except DataError as e:
        logging.warning("Data error: %s", e)
        send(chat_id, DATA_ERROR, markup([MENU_ROW]))
    except Exception:
        logging.exception("Callback %s failed", kind)


def on_message(msg):
    if "from" not in msg or msg["from"].get("is_bot"):
        return
    chat = msg["chat"]
    chat_id = chat["id"]
    uid = msg["from"]["id"]
    private = chat.get("type") == "private"
    text = (msg.get("text") or "").strip()
    if text.startswith("/"):
        parts = text.split(None, 1)
        cmd = parts[0][1:].split("@")[0].lower()
        on_command(chat_id, uid, cmd, parts[1].strip() if len(parts) > 1 else "")
        return
    if not private:
        return  # in groups only commands are handled
    if not text:
        send_menu(chat_id, "I work with text messages. 👇 Pick a tool:")
        return
    if STATE.get(uid):
        process_text(chat_id, uid, text)
    else:
        send_menu(chat_id, "👇 Pick a tool to get started:")


USER_LOCKS = defaultdict(threading.Lock)


def handle_update(update):
    try:
        if "message" in update:
            uid = update["message"].get("from", {}).get("id", 0)
            with USER_LOCKS[uid]:
                on_message(update["message"])
        elif "callback_query" in update:
            uid = update["callback_query"]["from"]["id"]
            with USER_LOCKS[uid]:
                on_callback(update["callback_query"])
    except Exception:
        logging.exception("Error while handling update")


def description():
    return ("💹 A free set of %d forex calculators and tools: currency converter, price lookup, pip value, "
            "position size, margin, profit/loss, risk/reward, pivot points, Fibonacci, market sessions and a glossary.\n\n"
            "Educational tools only - no trade signals, no sign-up, nothing saved. Tap Start!" % len(TOOLS))


def main():
    logging.info("%s starting (standard library only, no pip needed)", BOT_NAME)
    if not TOKEN:
        sys.exit("Set the BOT_TOKEN environment variable first.")
    api("deleteWebhook")
    me = api("getMe")
    if me:
        logging.info("Logged in as @%s", me.get("username"))
    else:
        logging.error("Could not log in. Check that BOT_TOKEN is correct.")
    commands = [("menu", "Open the tool menu")]
    commands += [(k, v[2][:60]) for k, v in TOOLS.items()]
    commands += [("help", "List all tools"), ("disclaimer", "Important risk notice"), ("privacy", "How your data is handled")]
    api("setMyCommands", commands=[{"command": c, "description": d} for c, d in commands])
    api("setMyDescription", description=description())
    api("setMyShortDescription", short_description="Free forex calculators & tools: pips, position size, margin, converter, sessions. Educational only.")
    logging.info("%s is running...", BOT_NAME)

    pool = ThreadPoolExecutor(max_workers=8)
    offset = None
    while True:
        params = {"timeout": 30, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            params["offset"] = offset
        try:
            updates = api("getUpdates", **params)
        except Exception as e:
            logging.error("Network error: %s", e)
            time.sleep(5)
            continue
        if updates is None:
            time.sleep(5)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            pool.submit(handle_update, update)


if __name__ == "__main__":
    main()
