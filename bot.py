# Telegram-бот "Світло 14.1" — запускається GitHub Actions кожні ~15 хв.
# Пише в Telegram: коли графік змінився, перед відключенням і зранку зведення.

import json, os, re, urllib.request, urllib.parse
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

QUEUE = "14-1"
URL = f"https://bezsvitla.com.ua/kyiv/cherha-{QUEUE}"
WARN_MIN = 30          # попереджати, якщо відключення почнеться протягом стількох хвилин
MORNING_HOUR = 7       # о котрій надсилати ранкове зведення
STATE = "state.json"
TZ = ZoneInfo("Europe/Kyiv")
ICON = {"off": "🔴", "on": "🟢", "maybe": "🟡", "?": "⚪️"}

TOKEN = os.environ["TG_TOKEN"]
CHAT = os.environ["TG_CHAT"]


def send(text):
    data = urllib.parse.urlencode({"chat_id": CHAT, "text": text,
                                   "disable_web_page_preview": "true"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data, timeout=30)


def load():
    req = urllib.request.Request(URL, headers={
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148",
        "Accept-Language": "uk-UA,uk;q=0.9"})
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")

    items, seen = [], set()
    for m in re.finditer(r"(\d{2}):(\d{2})\s*(?:–|—|-|&ndash;|&mdash;)\s*(\d{2}):(\d{2})", html):
        if m.group(0) in seen:
            continue
        seen.add(m.group(0))
        before = html[max(0, m.start() - 700):m.start()]
        after = html[m.start():m.start() + 300]
        items.append({"from": f"{m[1]}:{m[2]}", "to": f"{m[3]}:{m[4]}",
                      "status": classify(before, after)})
    upd = re.search(r"Оновлено:\s*([\d.]+\s+[\d:]+)", html)
    return trim(items), (upd.group(1) if upd else "?")


def classify(before, after):
    txt = (before[-250:] + after).lower()
    if re.search(r"немає світла|відключ|без світла|outage", txt): return "off"
    if re.search(r"світло є|є світло|з світлом", txt): return "on"
    if "можлив" in txt: return "maybe"
    classes = " ".join(re.findall(r'class="[^"]*"', before)[-3:]).lower()
    if re.search(r"red|rose|danger|\boff\b|no-?light|outage|dark|black", classes): return "off"
    if re.search(r"green|emerald|success|\bon\b|has-?light", classes): return "on"
    if re.search(r"yellow|amber|orange|warning|maybe|possible", classes): return "maybe"
    return "?"


def trim(items):
    out = []
    for it in items:
        if out and it["from"] != out[-1]["to"]: break
        if not out and it["from"] != "00:00": continue
        out.append(it)
        if it["to"] == "24:00": break
    return out or items


def schedule_text(items, updated):
    lines = [f"{ICON[i['status']]} {i['from']}–{i['to']}" for i in items]
    return "\n".join(lines) + f"\n\nОновлено: {updated}\n{URL}"


def main():
    try:
        state = json.load(open(STATE))
    except Exception:
        state = {}

    now = datetime.now(TZ)
    today = now.strftime("%Y-%m-%d")
    q = QUEUE.replace("-", ".")

    try:
        items, updated = load()
        if not items:
            raise ValueError("не знайшов графік на сторінці")
    except Exception as e:
        state["fails"] = state.get("fails", 0) + 1
        if state["fails"] == 4:  # ~1 година поспіль не вдається — повідомити один раз
            send(f"⚠️ Не можу отримати графік {q} вже ~годину: {e}")
        json.dump(state, open(STATE, "w"), ensure_ascii=False)
        return
    if state.get("fails", 0) >= 4:
        send("✅ Знову отримую графік.")
    state["fails"] = 0

    sig = "|".join(f"{i['from']}-{i['to']}:{i['status']}" for i in items)

    if not state.get("sig"):
        send(f"✅ Бот працює. Графік {q} на сьогодні:\n\n" + schedule_text(items, updated))
    elif state["sig"] != sig:
        send(f"⚡ Графік {q} змінився:\n\n" + schedule_text(items, updated))
    elif now.hour == MORNING_HOUR and state.get("morning") != today:
        send(f"☀️ Графік {q} на сьогодні:\n\n" + schedule_text(items, updated))
    if now.hour >= MORNING_HOUR:
        state["morning"] = today

    warned = state.get("warned", []) if state.get("day") == today else []
    for i in items:
        if i["status"] != "off":
            continue
        h, m = map(int, i["from"].split(":"))
        start = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if timedelta(0) < start - now <= timedelta(minutes=WARN_MIN) and i["from"] not in warned:
            mins = int((start - now).total_seconds() // 60) + 1
            send(f"🔌 Через ~{mins} хв ({i['from']}) вимкнуть світло, до {i['to']}. Заряди все!")
            warned.append(i["from"])

    state.update({"sig": sig, "day": today, "warned": warned})
    json.dump(state, open(STATE, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()