"""Картинка сигнала в стиле скриншота: свечи, точка входа, линия стопа, RSI снизу."""
import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from datetime import datetime, timedelta, timezone

BG = "#0f131a"
GRID = "#232a35"
TXT = "#9aa4b2"
UP = "#26a69a"
DOWN = "#ef5350"
MSK = timezone(timedelta(hours=3))


def render(c, ind, sig, bars=70):
    i = sig["i"]
    start = max(0, i - bars + 1)
    seg = c[start:i + 1]
    rsi = ind["rsi"][start:i + 1]
    n = len(seg)

    fig, (ax, ax2) = plt.subplots(
        2, 1, figsize=(6.7, 11), dpi=100, sharex=True,
        gridspec_kw={"height_ratios": [3, 1.3], "hspace": 0.05})
    fig.patch.set_facecolor(BG)
    for a in (ax, ax2):
        a.set_facecolor(BG)
        a.grid(color=GRID, linewidth=0.8)
        a.tick_params(colors=TXT, labelsize=11)
        a.yaxis.tick_right()
        for sp in a.spines.values():
            sp.set_color(GRID)

    w = 0.6
    for x, k in enumerate(seg):
        col = UP if k["c"] >= k["o"] else DOWN
        ax.vlines(x, k["l"], k["h"], color=col, linewidth=1)
        lo, hi = sorted((k["o"], k["c"]))
        ax.add_patch(plt.Rectangle((x - w / 2, lo), w, max(hi - lo, 1e-12),
                                   color=col, linewidth=0))

    last = n - 1
    long_ = sig["side"] == "LONG"
    # стоп: точка на экстремуме и пунктир до входа
    sx = sig["swing_i"] - start if sig.get("swing_i") is not None else last
    sy = seg[sx]["l"] if (sig.get("swing_i") is not None and long_) else \
        seg[sx]["h"] if sig.get("swing_i") is not None else sig["sl"]
    ax.hlines(sig["sl"], sx, last, colors=DOWN, linestyles="--", linewidth=2.2)
    ax.scatter([sx], [sy], s=260, color=DOWN, zorder=5)
    ax.scatter([last], [sig["entry"]], s=260, color="#2ecc40", zorder=5)
    ax.axvline(last, color="#c0392b", linestyle=":", linewidth=1)
    ax.axvline(last - 1, color="#3b5bdb", linestyle=":", linewidth=1)

    # RSI снизу с точками
    xs = [x for x, v in enumerate(rsi) if v is not None]
    ax2.plot(xs, [rsi[x] for x in xs], color="#5b9cf5", linewidth=1.5)
    lvl = 40 if long_ else 60
    ax2.axhline(lvl, color="#c9a227", linestyle="--", linewidth=1)
    if rsi[sx] is not None:
        ax2.scatter([sx], [rsi[sx]], s=200, color="#e0a030", zorder=5)
    if last >= 1 and rsi[last - 1] is not None:
        ax2.scatter([last - 1], [rsi[last - 1]], s=200, color="#a970ff", zorder=5)
    if rsi[last] is not None:
        ax2.scatter([last], [rsi[last]], s=200, color=DOWN, zorder=5)

    ticks = list(range(0, n, max(1, n // 3)))
    ax2.set_xticks(ticks)
    ax2.set_xticklabels([datetime.fromtimestamp(seg[t]["t"] / 1000, MSK).strftime("%d.%m\n%H:%M")
                         for t in ticks])
    ax.set_xlim(-1, n + 2)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=BG, bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()
