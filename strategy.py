"""Стратегия: вход по тренду после отката (EMA50/EMA200 + RSI + ATR).

Все настройки — в блоке ниже. Меняй их и прогоняй backtest.py,
чтобы видеть, как это влияет на результат.
"""
import json
import time
import urllib.parse
import urllib.request

# ---------- НАСТРОЙКИ ----------
SYMBOLS = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT",
    "ADAUSDT", "AVAXUSDT", "LINKUSDT", "TONUSDT", "SUIUSDT", "LTCUSDT",
]
TF = "15m"           # таймфрейм сигналов
RSI_LOW = 40         # лонг: RSI был ниже и пересёк вверх
RSI_HIGH = 60        # шорт: RSI был выше и пересёк вниз
SL_ATR = 1.5         # запасной стоп, если минимум слишком близко/далеко
SWING = 30           # стоп за минимумом/максимумом последних 30 свечей
SL_BUF = 0.001       # отступ стопа за экстремум (0.1%)
TP1_R = 1.0          # тейк 1 = 1 риск (фиксируем половину, стоп в безубыток)
TP2_R = 2.0          # тейк 2 = 2 риска
MAX_HOURS = 24       # если за сутки ничего не сработало — закрываем по рынку
FEE = 0.001          # комиссия биржи туда-обратно (0.1%)
# --------------------------------

# Публичное зеркало рыночных данных Binance: без ключей, работает с серверов GitHub
BASE = "https://data-api.binance.vision/api/v3/klines"
TF_MS = {"15m": 900_000, "1h": 3600_000, "4h": 4 * 3600_000, "1d": 24 * 3600_000}


def klines(symbol, interval=TF, limit=300, start_time=None):
    """Только ЗАКРЫТЫЕ свечи."""
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    if start_time:
        params["startTime"] = int(start_time)
    url = BASE + "?" + urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                data = json.loads(r.read())
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3)
    now = int(time.time() * 1000)
    return [
        {"t": k[0], "T": k[6], "o": float(k[1]), "h": float(k[2]),
         "l": float(k[3]), "c": float(k[4]), "v": float(k[5])}
        for k in data if k[6] < now
    ]


# ---------- индикаторы ----------
def ema(vals, n):
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    k = 2 / (n + 1)
    e = sum(vals[:n]) / n
    out[n - 1] = e
    for i in range(n, len(vals)):
        e = vals[i] * k + e * (1 - k)
        out[i] = e
    return out


def rsi(vals, n=14):
    out = [None] * len(vals)
    if len(vals) <= n:
        return out
    g = l = 0.0
    for i in range(1, n + 1):
        d = vals[i] - vals[i - 1]
        g += max(d, 0)
        l += max(-d, 0)
    ag, al = g / n, l / n
    out[n] = 100 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(n + 1, len(vals)):
        d = vals[i] - vals[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
        out[i] = 100 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def atr(c, n=14):
    tr = []
    for i, k in enumerate(c):
        if i == 0:
            tr.append(k["h"] - k["l"])
        else:
            pc = c[i - 1]["c"]
            tr.append(max(k["h"] - k["l"], abs(k["h"] - pc), abs(k["l"] - pc)))
    out = [None] * len(c)
    if len(c) < n:
        return out
    a = sum(tr[:n]) / n
    out[n - 1] = a
    for i in range(n, len(c)):
        a = (a * (n - 1) + tr[i]) / n
        out[i] = a
    return out


def indicators(c):
    closes = [k["c"] for k in c]
    return {"ema50": ema(closes, 50), "ema200": ema(closes, 200),
            "rsi": rsi(closes), "atr": atr(c)}


# ---------- сигнал ----------
def signal_at(c, ind, i):
    if i < 201:
        return None
    k = c[i]
    e50, e200 = ind["ema50"][i], ind["ema200"][i]
    r, rp, a = ind["rsi"][i], ind["rsi"][i - 1], ind["atr"][i]
    if None in (e50, e200, r, rp, a):
        return None
    side = None
    if k["c"] > e200 and e50 > e200 and rp < RSI_LOW <= r and k["c"] > k["o"]:
        side = "LONG"
    elif k["c"] < e200 and e50 < e200 and rp > RSI_HIGH >= r and k["c"] < k["o"]:
        side = "SHORT"
    if not side:
        return None
    vavg = sum(x["v"] for x in c[i - 20:i]) / 20
    d = 1 if side == "LONG" else -1
    entry = k["c"]
    win = c[i - SWING:i + 1]
    if side == "LONG":
        j = min(range(len(win)), key=lambda x: win[x]["l"])
        swing = win[j]["l"]
        sl = swing * (1 - SL_BUF)
    else:
        j = max(range(len(win)), key=lambda x: win[x]["h"])
        swing = win[j]["h"]
        sl = swing * (1 + SL_BUF)
    risk = abs(entry - sl)
    if risk < 0.5 * a or risk > 4 * a:  # экстремум неудобный — стоп по ATR
        risk = SL_ATR * a
        sl = entry - d * risk
        j = None
    return {
        "swing_i": (i - SWING + j) if j is not None else None, "i": i,
        "side": side, "entry": entry,
        "sl": sl,
        "tp1": entry + d * risk * TP1_R,
        "tp2": entry + d * risk * TP2_R,
        "risk": risk, "rsi": r, "rsi_prev": rp, "ema50": e50, "ema200": e200,
        "atr": a, "vol_ratio": (k["v"] / vavg) if vavg else 0,
        "t": k["t"], "T": k["T"],
    }


# ---------- сопровождение сделки ----------
def new_trade(symbol, sig):
    tr = dict(sig)
    tr.update({"symbol": symbol, "stage": "open", "closed": False,
               "r": 0.0, "checked": sig["T"] + 1})
    return tr


def _close(tr, r, ev, events):
    tr["r"] = round(r - FEE * tr["entry"] / tr["risk"], 3)
    tr["closed"] = True
    events.append(ev)


def step(tr, k):
    """Прогоняет одну свечу по сделке. Возвращает события: TP1, TP2, SL, BE, TIMEOUT."""
    ev = []
    if tr["closed"]:
        return ev
    d = 1 if tr["side"] == "LONG" else -1
    hit = lambda lvl: (k["h"] >= lvl) if d == 1 else (k["l"] <= lvl)
    hit_sl = (k["l"] <= tr["sl"]) if d == 1 else (k["h"] >= tr["sl"])

    if tr["stage"] == "open":
        if hit_sl:  # если в одной свече и стоп, и тейк — считаем стоп (честно)
            _close(tr, -1.0, "SL", ev)
            return ev
        if hit(tr["tp1"]):
            tr["stage"] = "tp1"
            tr["sl"] = tr["entry"]
            ev.append("TP1")
            if hit(tr["tp2"]):
                _close(tr, 0.5 * TP1_R + 0.5 * TP2_R, "TP2", ev)
            return ev
    else:  # после TP1: половина зафиксирована, стоп в безубытке
        if hit_sl:
            _close(tr, 0.5 * TP1_R, "BE", ev)
            return ev
        if hit(tr["tp2"]):
            _close(tr, 0.5 * TP1_R + 0.5 * TP2_R, "TP2", ev)
            return ev

    if k["T"] - tr["T"] > MAX_HOURS * 3600_000:
        part = 1.0 if tr["stage"] == "open" else 0.5
        locked = 0.0 if tr["stage"] == "open" else 0.5 * TP1_R
        move_r = (k["c"] - tr["entry"]) * d / tr["risk"]
        tr["exit"] = k["c"]
        _close(tr, locked + part * move_r, "TIMEOUT", ev)
    return ev
