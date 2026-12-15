"""Проверка стратегии на истории (~5-6 месяцев 4h-свечей).
Результат печатается в лог и, если задан TG_ADMIN_ID, приходит тебе в личку."""
import os

from strategy import SYMBOLS, TF, klines, indicators, signal_at, new_trade, step
import bot


def run_symbol(sym):
    c = klines(sym, TF, 1000)
    ind = indicators(c)
    trades, tr = [], None
    for i in range(len(c)):
        if tr:
            step(tr, c[i])
            if tr["closed"]:
                trades.append(tr)
                tr = None
            continue
        sig = signal_at(c, ind, i)
        if sig and i < len(c) - 1:
            tr = new_trade(sym, sig)
    return trades


def main():
    lines, allt = [], []
    for sym in SYMBOLS:
        try:
            t = run_symbol(sym)
        except Exception as e:
            lines.append(f"{sym}: ошибка {e}")
            continue
        allt += t
        if t:
            w = sum(1 for x in t if x["r"] > 0)
            lines.append(f"{sym}: {len(t)} сд., {w / len(t) * 100:.0f}% в плюс, "
                         f"{sum(x['r'] for x in t):+.1f}R")
        else:
            lines.append(f"{sym}: сигналов не было")
    if allt:
        w = sum(1 for x in allt if x["r"] > 0)
        total = sum(x["r"] for x in allt)
        head = (f"🧪 Бэктест {TF}, ~{1000 * 4 // 24} дней\n"
                f"Сделок: {len(allt)} | в плюс: {w / len(allt) * 100:.0f}% | "
                f"итог: {total:+.1f}R | в среднем {total / len(allt):+.2f}R на сделку\n"
                f"(R = риск на сделку. При риске 1% депозита +10R ≈ +10%)\n")
    else:
        head = "🧪 Бэктест: сигналов не найдено\n"
    text = head + "\n" + "\n".join(lines)
    print(text)
    admin = os.environ.get("TG_ADMIN_ID")
    if admin:
        os.environ["TG_CHAT_ID"] = admin
        bot.tg(text)


if __name__ == "__main__":
    main()
