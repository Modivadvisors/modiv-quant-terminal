"""One-page picture card of a strategy (D-054): how it works in steps, a real trade from its own backtest drawn on
the price, and what the backtest made. A PNG, sized so the text reads on a phone.

The example is always the **most recent finished** trade, win or lose, never a hand-picked one. No LLM."""

from __future__ import annotations

import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from quant.reports.explain import clue, steps  # noqa: E402
from quant.reports.explain import title as plain_title  # noqa: E402

BG, INK, SOFT, GRID = "#191919", "#efefef", "#a8a8a8", "#333333"
BLUE, ORANGE = "#338ced", "#e76624"
W, DPI, M = 5.4, 200, 0.32  # inches wide (1,080 px), left/right margin
STAGE = {"live": "LIVE: trading the paper account", "probation": "ON PROBATION: small real position, paper account",
         "shadow": "SHADOW: practising with $0 on live prices"}


def _axes(fig, H, top, h, left=0.62, right=0.75):
    ax = fig.add_axes([left / W, 1 - (top + h) / H, (W - left - right) / W, h / H], facecolor=BG)
    for k in ("top", "right", "left"):
        ax.spines[k].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=SOFT, labelsize=8.5, length=0)
    ax.grid(axis="y", color=GRID, lw=0.7)
    ax.set_axisbelow(True)
    return ax


def _dates(ax):
    loc = mdates.AutoDateLocator(minticks=3, maxticks=5)
    ax.xaxis.set_major_locator(loc)
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc, show_offset=False))


def _end(ax, x, y, text, dy=0):
    ax.annotate(text, (x, y), xytext=(6, dy), textcoords="offset points", color=INK, fontsize=8.5, va="center", annotation_clip=False)


def _spread(ax, ends):
    """End labels of several lines, pushed at least 11 points apart."""
    ax.figure.canvas.draw()
    pts = sorted((ax.transData.transform((mdates.date2num(x), y))[1] * 72 / DPI, x, y, t) for x, y, t in ends)
    prev = -1e9
    for py, x, y, t in pts:
        at = max(py, prev + 11)
        _end(ax, x, y, t, at - py)
        prev = at


def last_trade(trades: pd.DataFrame, min_bars: int = 1):
    """The most recent finished trade, or None."""
    if trades is None or not len(trades):
        return None
    t = trades[trades["exit"].notna() & (trades["bars"] >= min_bars)]
    return None if t.empty else t.sort_values(["exit", "entry", "symbol"]).iloc[-1]


def _marks(ax, t, y0=None, y1=None):
    e, x = pd.Timestamp(t["entry"]), pd.Timestamp(t["exit"])
    ax.axvspan(e, x, color=BLUE, alpha=0.13, lw=0)
    for d, y, m, s, dy in ((e, y0, "^", "BUY", -15), (x, y1, "v", "SELL", 13)):
        ax.plot([d], [y], m, ms=10, color=ORANGE, mec=BG, mew=1.5, zorder=5)
        ax.annotate(s, (d, y), xytext=(0, dy), textcoords="offset points", ha="center", va="center", color=INK, fontsize=8.5, weight="bold")


def _window(md, t, before):
    d, e, x = md.dates, pd.Timestamp(t["entry"]).normalize(), pd.Timestamp(t["exit"]).normalize()
    i, j = d.searchsorted(e), d.searchsorted(x)
    return slice(max(0, i - before), min(len(d), j + 12))


def _overlays(s, px, md, sym):
    p, f = s.params, s.family
    if f == "high52":
        return {"1-year high": px.rolling(252, min_periods=200).max()}
    if f == "trend_ma":
        return {f"{p['fast']}-day avg": px.rolling(p["fast"]).mean(), f"{p['slow']}-day avg": px.rolling(p["slow"]).mean()}
    if f == "donchian":
        return {f"{p['n_entry']}-day high": md.px("high")[sym].shift(1).rolling(p["n_entry"]).max()}
    if f in ("rsi2", "boll_z"):
        return {"200-day avg": px.rolling(200).mean()}
    return {}


def _signal(s, md, store, sym):
    """(title, series, threshold, its name) of the indicator that triggers the buy, or None."""
    from quant.features import primitives as F

    p, f = s.params, s.family
    if f == "rsi2":
        return "The trigger: 2-day RSI", F.rsi(md, 2)[sym], p["thr"], f"buy below {p['thr']}"
    if f == "ibs":
        return "The trigger: where it closed in the day's range", F.ibs(md)[sym], p["thr"], f"buy below {p['thr']:g}"
    if f == "boll_z":
        return "The trigger: distance from the 20-day average", F.boll_z(md, 20)[sym], -p["z"], f"buy below {-p['z']:g}"
    if f == "generated" and p["genome"].get("conds"):
        key, op, th = p["genome"]["conds"][0]
        pr = F.by_key(key)
        if pr.kind != "flag":
            x = store.scaled(pr) if pr.kind == "z" else store.raw(pr)
            return f"The trigger: {clue(key).split(' (')[0]}", x[sym], th, f"{'above' if op == '>' else 'below'} {th:g}"
    return None


def _draw_trade(fig, H, y, s, md, store, t):
    sym = t["symbol"]
    win = _window(md, t, 150 if s.family == "high52" else max(45, int(t["bars"])))
    px = md.px("close")[sym]
    ax = _axes(fig, H, y, 1.75)
    ends = []
    for (name, o), c in zip(_overlays(s, px, md, sym).items(), (SOFT, ORANGE), strict=False):
        o = o.iloc[win].dropna()
        ax.plot(o.index, o, color=c, lw=1.4)
        if len(o):
            ends.append((o.index[-1], o.iloc[-1], name))
    x = px.iloc[win].dropna()
    ax.plot(x.index, x, color=BLUE, lw=2, solid_capstyle="round")
    ends.append((x.index[-1], x.iloc[-1], sym))
    ax.margins(y=0.2)
    _marks(ax, t, t["entry_px"], t["exit_px"])
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}" if x.max() > 20 else f"${v:,.1f}"))
    _dates(ax)
    _spread(ax, ends)
    sig = _signal(s, md, store, sym)
    if not sig:
        return 2.05
    title, v, th, name = sig
    fig.text(M / W, 1 - (y + 2.2) / H, textwrap.shorten(title, 62, placeholder="…"), color=SOFT, fontsize=9.5, va="center")
    b = _axes(fig, H, y + 2.35, 0.8)
    v = v.iloc[win].dropna()
    b.plot(v.index, v, color=BLUE, lw=1.6)
    b.axhline(th, color=SOFT, lw=1.3, ls=(0, (5, 3)))
    b.axvspan(pd.Timestamp(t["entry"]), pd.Timestamp(t["exit"]), color=BLUE, alpha=0.13, lw=0)
    b.set_xlim(ax.get_xlim())
    _end(b, mdates.num2date(ax.get_xlim()[1]), th, name)
    b.set_xticklabels([])
    return 3.35


def pair_of(s, t, md):
    from quant.strategies.library import _pair_list, _pair_signals

    best = None
    i = max(md.dates.searchsorted(pd.Timestamp(t["entry"])) - 1, 0)  # decided at the close before the fill
    for a, b in _pair_list(s.params):
        if t["symbol"] in (a, b) and a in md.close and b in md.close:
            z = _pair_signals(md, a, b, s.params)[0]
            v = -z.iloc[i] if t["symbol"] == a else z.iloc[i]
            if best is None or v > best[0]:
                best = (v, a, b, z)
    return best[1:] if best else None


def _draw_pair(fig, H, y, s, md, t, pair):
    a, b, z = pair
    win = _window(md, t, 60)
    ax = _axes(fig, H, y, 1.55)
    ends = []
    for sym, c in ((a, BLUE), (b, ORANGE)):
        x = md.px("close")[sym].iloc[win].dropna()
        x = (x / x.iloc[0] - 1) * 100
        ax.plot(x.index, x, color=c, lw=2, solid_capstyle="round")
        ends.append((x.index[-1], x.iloc[-1], sym))
    ax.axvspan(pd.Timestamp(t["entry"]), pd.Timestamp(t["exit"]), color=BLUE, alpha=0.13, lw=0)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:+.0f}%"))
    _dates(ax)
    _spread(ax, ends)
    fig.text(M / W, 1 - (y + 2.0) / H, "The gap between them, in normal swings", color=SOFT, fontsize=9.5, va="center")
    g = _axes(fig, H, y + 2.15, 1.1)
    v = z.iloc[win].dropna()
    g.plot(v.index, v, color=BLUE, lw=1.8)
    side = -1 if t["symbol"] == a else 1
    for lv, name in ((side * s.params["entry_z"], "buy line"), (side * s.params["exit_z"], "sell line")):
        g.axhline(lv, color=SOFT, lw=1.3, ls=(0, (5, 3)))
        _end(g, mdates.num2date(ax.get_xlim()[1]), lv, name)
    g.set_xlim(ax.get_xlim())
    at = lambda d: float(v.iloc[max(v.index.searchsorted(pd.Timestamp(d)) - 1, 0)])  # noqa: E731
    g.margins(y=0.25)
    _marks(g, t, at(t["entry"]), at(t["exit"]))
    g.set_xticklabels([])
    return 3.45


def _draw_mix(fig, H, y, s, md, w):
    """Two bars per holding: how jumpy it has been, and the slice it gets because of that."""
    vol = (md.px("close")[w.index].pct_change(fill_method=None).tail(s.params.get("lookback", 63)).std() * np.sqrt(252)).sort_values(ascending=False)
    n = len(vol)
    h = 0.3 * n + 0.1
    for k, (title, v) in enumerate((("Jumpiness (yearly swings)", vol), ("Slice of the money", w.reindex(vol.index)))):
        left = 0.75 + k * 2.35
        fig.text(left / W, 1 - (y + 0.08) / H, title, color=SOFT, fontsize=9.5, va="center")
        ax = _axes(fig, H, y + 0.2, h, left=left, right=W - left - 1.7)
        ax.grid(False)
        ax.spines["bottom"].set_visible(False)
        ax.barh(range(n), v.to_numpy(), height=0.55, color=BLUE)
        ax.set_xlim(0, max(float(v.max()), 1e-9))
        ax.set_xticks([])
        ax.set_yticks(range(n), vol.index if k == 0 else [""] * n)
        ax.tick_params(axis="y", labelcolor=INK, labelsize=9.5)
        for i, q in enumerate(v):
            ax.annotate(f"{q:.0%}", (q, i), xytext=(4, 0), textcoords="offset points", color=INK, fontsize=9, va="center", annotation_clip=False)
    return h + 0.4


def _draw_invested(fig, H, y, gross):
    ax = _axes(fig, H, y, 1.5)
    g = gross.tail(504) * 100
    ax.fill_between(g.index, g, color=BLUE, alpha=0.13, lw=0)
    ax.plot(g.index, g, color=BLUE, lw=1.8)
    ax.set_ylim(0, 105)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    _dates(ax)
    return 1.85


def _draw_day(fig, H, y, bars, t):
    d = bars[(bars["symbol"] == t["symbol"]) & (bars["session"] == pd.Timestamp(t["entry"]).tz_localize(None).normalize())]
    if d.empty:
        return None
    ax = _axes(fig, H, y, 1.75)
    ts = d["ts"].dt.tz_convert("America/New_York").dt.tz_localize(None)
    ax.plot(ts, d["close"], color=BLUE, lw=2)
    ax.margins(y=0.2)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%-I:%M"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))
    _end(ax, ts.iloc[-1], d["close"].iloc[-1], t["symbol"])
    return 2.05


def _growth(fig, H, y, eq, spy):
    ax = _axes(fig, H, y, 1.7)
    e = eq / eq.iloc[0] * 10000
    b = spy.reindex(e.index, method="ffill").dropna()
    b = b / b.iloc[0] * 10000
    ax.plot(b.index, b, color=SOFT, lw=1.5)
    ax.plot(e.index, e, color=BLUE, lw=2)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v / 1000:,.0f}K"))
    _dates(ax)
    _spread(ax, [(e.index[-1], e.iloc[-1], "This"), (b.index[-1], b.iloc[-1], "S&P 500")])
    return 2.05


def render(s, md, status: str, equity: pd.Series, trades: pd.DataFrame, metrics: dict, path, store=None, bars=None,
           weights: pd.DataFrame | None = None) -> dict:
    """Draw the card to ``path``. ``equity`` (growth of 1) and ``metrics`` are the official stored backtest. Returns {"title", "steps", "example"} for the email's text version."""
    from quant.features.primitives import FeatureStore

    store = store or FeatureStore(md)
    st = steps(s)
    lines = [(k, textwrap.wrap(v, 54, break_on_hyphens=False)) for k, v in st.items()]
    name = textwrap.wrap(plain_title(s), 30)
    H = 40.0  # drawn on a tall sheet, then cropped to the content
    fig = plt.figure(figsize=(W, H), facecolor=BG, dpi=DPI)
    y = 0.34
    say = lambda t, size, c=INK, **k: fig.text(M / W, 1 - y / H, t, color=c, fontsize=size, va="center", **k)  # noqa: E731
    say("MODIV QUANT TERMINAL  ·  NEW STRATEGY", 8.5, SOFT, weight="bold")
    for ln in name:
        y += 0.33
        say(ln, 18, weight="bold")
    y += 0.3
    fig.text(M / W, 1 - y / H, "●", color=ORANGE, fontsize=10, va="center")
    fig.text((M + 0.18) / W, 1 - y / H, STAGE.get(status, status.upper()), color=INK, fontsize=10, va="center")
    y += 0.22

    def heading(t, sub=None):
        nonlocal y
        y += 0.2
        fig.add_artist(plt.Line2D([M / W, 1 - M / W], [1 - y / H] * 2, color=GRID, lw=0.8))
        y += 0.24
        say(t, 12.5, weight="bold")
        for ln in textwrap.wrap(sub or "", 68, break_on_hyphens=False):
            y += 0.2
            say(ln, 9.5, SOFT)
        y += 0.2

    heading("How it works")
    for i, (k, ls) in enumerate(lines):
        y += 0.1
        fig.text((M + 0.09) / W, 1 - y / H, str(i + 1) if i < 4 else "?", color=BG, fontsize=9.5, weight="bold", va="center", ha="center",
                 bbox={"boxstyle": "circle,pad=0.25", "fc": SOFT, "ec": "none"})
        fig.text((M + 0.36) / W, 1 - y / H, k, color=SOFT, fontsize=9.5, va="center")
        for ln in ls:
            y += 0.21
            fig.text((M + 0.36) / W, 1 - y / H, ln, color=INK, fontsize=11, va="center")
        y += 0.2

    t = last_trade(trades, 1)
    w_now = (weights.iloc[-1] if weights is not None and len(weights) else pd.Series(dtype=float))
    w_now = w_now[w_now.abs() > 1e-6]
    example = ""
    if s.family == "inverse_vol" and len(w_now):
        heading("What it looks like now", "The calmer the fund, the bigger its slice. Left: how much each one swings. Right: how much of the money it gets.")
        y += _draw_mix(fig, H, y, s, md, w_now)
    elif s.family in ("vol_target", "calendar", "overnight") and weights is not None:
        heading("What it looks like", "How much of its money was invested, over the last two years. The rest sat in cash.")
        y += _draw_invested(fig, H, y + 0.05, weights.abs().sum(axis=1))
    elif t is not None:
        e, x = pd.Timestamp(t["entry"]), pd.Timestamp(t["exit"])
        held = (x - e).days
        res = "gained" if t["ret"] > 0 else "lost"
        when = "the same day" if held == 0 else "1 day later" if held == 1 else f"{held} days later"
        half = " (the half it bought)" if s.params.get("long_short") else ""
        example = (f"Its latest finished trade in the backtest{half}: bought {t['symbol']} on {e:%b %-d, %Y}, sold {when}, "
                   f"{res} {abs(t['ret']):.1%} before costs.")
        heading("A real example", example + " Not hand-picked: this is always the most recent one.")
        y += 0.05
        pair = pair_of(s, t, md) if s.family.startswith("pair") else None
        if pair:
            y += _draw_pair(fig, H, y, s, md, t, pair)
        elif getattr(s, "timeframe", "1d") == "15m":
            y += (_draw_day(fig, H, y, bars, t) if bars is not None else None) or 0
        else:
            y += _draw_trade(fig, H, y, s, md, store, t)

    eq = equity.dropna()
    if len(eq) > 20 and "SPY" in md.close:
        heading(f"$10,000 in the backtest since {eq.index[0]:%Y}", "After trading costs. Simulated on past prices, not real results.")
        y += 0.05 + _growth(fig, H, y + 0.05, eq, md.px("close")["SPY"])
        cells = [("Average year", f"{metrics['oos_cagr']:+.1%}"), ("Worst drop", f"-{abs(metrics['oos_max_dd']):.1%}"),
                 ("Sharpe (bar: 1.0)", f"{metrics['oos_sharpe']:.2f}")]
        y += 0.12
        for i, (k, v) in enumerate(cells):
            left = M + i * (W - 2 * M) / 3
            fig.text(left / W, 1 - y / H, k, color=SOFT, fontsize=9, va="center")
            fig.text(left / W, 1 - (y + 0.26) / H, v, color=INK, fontsize=15, weight="bold", va="center")
        y += 0.5
        verdict = ("Passed every one of our tests." if metrics.get("passed") else
                   "Not proven: it hasn't passed all of our tests." if metrics.get("passed") is not None else "")
        for ln in textwrap.wrap(verdict + " Sharpe is return per unit of risk. Past results don't promise future ones.", 68):
            y += 0.2
            say(ln, 9.5, SOFT)
    y += 0.35
    fig.savefig(path, dpi=DPI, facecolor=BG, bbox_inches=matplotlib.transforms.Bbox([[0, H - y], [W, H]]))
    plt.close(fig)
    return {"title": " ".join(name), "steps": st, "example": example}


BUCKET, KEY = "strategy-cards", "strategy_cards"


def _put(ctx, path, name: str) -> str:
    """Store the PNG in a private bucket and return a link that expires (config ``cards.link_days``)."""
    import requests

    base = ctx.secrets.supabase_url.rstrip("/") + "/storage/v1"
    h = {"apikey": ctx.secrets.supabase_service_key, "Authorization": f"Bearer {ctx.secrets.supabase_service_key}"}
    if requests.get(f"{base}/bucket/{BUCKET}", headers=h, timeout=30).status_code != 200:
        requests.post(f"{base}/bucket", headers=h, json={"id": BUCKET, "name": BUCKET, "public": False}, timeout=30).raise_for_status()
    with open(path, "rb") as fh:
        requests.post(f"{base}/object/{BUCKET}/{name}", headers={**h, "Content-Type": "image/png", "x-upsert": "true"},
                      data=fh.read(), timeout=60).raise_for_status()
    r = requests.post(f"{base}/object/sign/{BUCKET}/{name}", headers=h, timeout=30,
                      json={"expiresIn": int(ctx.cfg["cards"]["link_days"]) * 86400})
    r.raise_for_status()
    return base + r.json()["signedURL"]


def due(status: dict[str, str], family: dict[str, str], sharpe: dict[str, float], state: dict, limit: int) -> list[str]:
    """Which strategies are new tonight (D-054): one that starts trading the account for the first time, or the best
    seated one of a design (family) the engine has never had. Shadow variants of known designs don't count."""
    out = [k for k, v in sorted(status.items()) if v in ("live", "probation") and k in family and k not in state["seen"]]
    covered = set(state["families"]) | {family[k] for k in out}
    for f in sorted({family[k] for k, v in status.items() if v == "shadow" and k in family} - covered):
        out.append(max((k for k, v in status.items() if v == "shadow" and family.get(k) == f), key=lambda k: sharpe.get(k) or -9.0))
    return out[:limit]


def make_cards(ctx, md, cands: dict, bars=None, put=_put) -> list[str]:
    """Nightly: draw a card for each new strategy and queue it for tonight's email (settings ``strategy_cards``;
    the email session clears ``pending``). The first run only notes what already exists. Returns the ids drawn."""
    import tempfile
    from pathlib import Path

    from quant.reports.explain import EXPLAIN

    status = {r["strategy_id"]: r["status"] for r in ctx.db.select("strategy_status")}
    state = ctx.db.get_setting(KEY)
    if not state:
        ctx.db.set_setting(KEY, {"families": sorted(EXPLAIN), "pending": [],
                                 "seen": sorted(k for k, v in status.items() if v in ("live", "probation"))})
        return []
    fam = {k: c.strategy.family for k, c in cands.items()}
    todo = due(status, fam, {k: c.result.get("oos_sharpe") for k, c in cands.items()}, state, int(ctx.cfg["cards"]["max_per_night"]))
    done = []
    for sid in todo:
        c = cands[sid]
        try:
            oos = c.returns.loc[pd.Timestamp(c.oos_start or ctx.cfg["validation"]["oos_start"]):].dropna()
            path = Path(tempfile.mkdtemp()) / f"{sid}.png"
            w = c.strategy.generate_signals(bars if getattr(c.strategy, "timeframe", "1d") == "15m" else md)
            card = render(c.strategy, md, status[sid], (1 + oos).cumprod(), c.trades, c.result, path, bars=bars, weights=w)
            url = put(ctx, path, path.name)
        except Exception as exc:  # a picture must never break the research run
            ctx.log.warn("report", f"No picture card for {sid}", error=str(exc)[:300], strategy_id=sid)
            continue
        state["pending"] = [p for p in state["pending"] if p["strategy_id"] != sid] + [
            {"strategy_id": sid, "stage": STAGE.get(status[sid], status[sid]), "url": url, "made_at": str(ctx.now), **card}]
        state["seen"] = sorted({*state["seen"], sid})
        state["families"] = sorted({*state["families"], fam[sid]})
        done.append(sid)
    if done:
        ctx.db.set_setting(KEY, state)
        ctx.log.info("report", f"Picture card ready for {len(done)} new strateg{'y' if len(done) == 1 else 'ies'}", ids=done)
    return done
