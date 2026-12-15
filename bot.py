"""Запускается по расписанию (GitHub Actions): проверяет открытые сделки,
пишет результаты, ищет новые сигналы и публикует их в канал."""
import json
import os
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

from strategy import (SYMBOLS, TF, TP1_R, TP2_R,
                      klines, indicators, signal_at, new_trade, step)

STATE = "state.json"
SHOW_TP = True       # строка с тейками под сигналом (False — ровно как на скриншоте)
SHOW_REASON = False  # короткое объяснение «почему» под сигналом
MSK = timezone(timedelta(hours=3))


def load():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"open": [], "closed": [], "seen": []}


def save(st):
    st["seen"] = st["seen"][-500:]
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def tg(text, reply_to=None):
    token, chat = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT_ID")
    if not token or not chat:
        print(text, "\n" + "-" * 40)
        return None
    payload = {"chat_id": chat, "text": text, "parse_mode": "HTML",
               "disable_web_page_preview": "true"}
    if reply_to:
        payload["reply_to_message_id"] = reply_to
        payload["allow_sending_without_reply"] = "true"
    data = urllib.parse.urlencode(payload).encode()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    with urllib.request.urlopen(url, data, timeout=20) as r:
        return json.loads(r.read())["result"]["message_id"]


def tg_photo(png, caption):
    token, chat = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT_ID")
    if not token or not chat:
        with open("last_signal.png", "wb") as f:
            f.write(png)
        print(caption, "\n[картинка: last_signal.png]\n" + "-" * 40)
        return None
    b = uuid.uuid4().hex
    parts = []
    for name, val in (("chat_id", chat), ("caption", caption), ("parse_mode", "HTML")):
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{val}\r\n'.encode())
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="s.png"\r\n'
                 f'Content-Type: image/png\r\n\r\n'.encode() + png + b"\r\n")
    parts.append(f"--{b}--\r\n".encode())
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendPhoto", data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["result"]["message_id"]


def fp(x):
    return f"{x:.1f}" if x >= 1000 else f"{x:.6g}"


def pct(a, b):
    return f"{(b - a) / a * 100:+.2f}%"


def coin(sym):
    return sym.replace("USDT", "")


def signal_text(sym, s):
    long_ = s["side"] == "LONG"
    head = "🟢 LONG" if long_ else "🔴 SHORT"
    when = datetime.fromtimestamp((s["T"] + 1) / 1000, MSK).strftime("%d.%m.%Y %H:%M")
    txt = (f"{head} {sym} {TF}\n"
           f"{when} MCK\n"
           f"ТВХ: {fp(s['entry'])} | SL: {fp(s['sl'])}")
    if SHOW_TP:
        txt += f"\nTP1: {fp(s['tp1'])} | TP2: {fp(s['tp2'])}"
    if SHOW_REASON:
        txt += ("\n\nТренд вверх (EMA50 > EMA200), RSI вышел из отката, стоп за последним минимумом."
                if long_ else
                "\n\nТренд вниз (EMA50 < EMA200), RSI развернулся вниз, стоп за последним максимумом.")
    return txt


def stats(st):
    cl = st["closed"]
    if not cl:
        return ""
    wins = sum(1 for t in cl if t["r"] > 0)
    total = sum(t["r"] for t in cl)
    return (f"\n\n📊 Статистика канала: {len(cl)} сделок, "
            f"{wins / len(cl) * 100:.0f}% в плюс, итог {total:+.1f}R")


def result_text(tr, ev, st):
    c = coin(tr["symbol"])
    if ev == "TP1":
        return (f"✅ #{c} Тейк 1 взят (+{TP1_R:g}R)! Половина зафиксирована, "
                f"стоп перенесён в безубыток — дальше без риска.")
    if ev == "TP2":
        return f"🚀 #{c} Тейк 2 взят! Сделка закрыта: <b>{tr['r']:+.2f}R</b>" + stats(st)
    if ev == "BE":
        return f"➖ #{c} Остаток закрыт в безубытке. Итог: <b>{tr['r']:+.2f}R</b>" + stats(st)
    if ev == "SL":
        return (f"❌ #{c} Стоп. Итог: <b>{tr['r']:+.2f}R</b>. Убытки — часть системы, "
                f"важна дистанция." + stats(st))
    if ev == "TIMEOUT":
        return (f"⏱ #{c} Закрыто по времени по {fp(tr['exit'])}. "
                f"Итог: <b>{tr['r']:+.2f}R</b>" + stats(st))
    return ""


def update_open(st):
    still = []
    for tr in st["open"]:
        try:
            ks = klines(tr["symbol"], TF, 1000, start_time=tr["checked"])
        except Exception as e:
            print("ошибка данных", tr["symbol"], e)
            still.append(tr)
            continue
        for k in ks:
            if k["t"] < tr["checked"]:
                continue
            events = step(tr, k)
            tr["checked"] = k["T"] + 1
            if tr["closed"]:
                st["closed"].append(tr)
            for ev in events:
                tg(result_text(tr, ev, st), reply_to=tr.get("msg_id"))
            if tr["closed"]:
                break
        if not tr["closed"]:
            still.append(tr)
    st["open"] = still


def find_new(st):
    busy = {t["symbol"] for t in st["open"]}
    for sym in SYMBOLS:
        if sym in busy:
            continue
        try:
            ks = klines(sym, TF, 300)
        except Exception as e:
            print("ошибка данных", sym, e)
            continue
        if len(ks) < 210:
            continue
        ind = indicators(ks)
        sig = signal_at(ks, ind, len(ks) - 1)
        key = f"{sym}-{ks[-1]['t']}"
        if not sig or key in st["seen"]:
            continue
        st["seen"].append(key)
        tr = new_trade(sym, sig)
        try:
            from chart import render
            png = render(ks, ind, sig)
            tr["msg_id"] = tg_photo(png, signal_text(sym, sig))
        except Exception as e:
            print("картинка не получилась:", e)
            tr["msg_id"] = tg(signal_text(sym, sig))
        st["open"].append(tr)


def main():
    st = load()
    update_open(st)
    find_new(st)
    save(st)
    print(f"Открыто: {len(st['open'])}, закрыто всего: {len(st['closed'])}")


if __name__ == "__main__":
    main()
