"""Plain-English walkthrough of every strategy family, for the picture card in the recap email (D-054).

``steps(s)`` returns what the strategy looks at, when it buys, how much, when it sells and why it might work, in
words a non-trader can follow. Written from the rules in ``library.py`` / ``intraday.py`` and the strategy's own
parameters: no LLM. Every family must have an entry; ``tests/test_cards.py`` fails when a new one lacks it."""

from __future__ import annotations

GROUPS = {"us_etf": "US-listed funds (stocks, sectors, bonds, gold)", "us_stock": "large US stocks",
          "ca_etf": "the Canada fund", "ca_stock": "large Canadian companies listed in New York",
          "us_sectors": "the 11 US sector funds"}


def _up(t: str) -> str:
    return t[:1].upper() + t[1:]


def _universe(s) -> str:
    u = list(s.universe)
    if len(u) == 1 and u[0] in GROUPS:
        return GROUPS[u[0]]
    if all(x in GROUPS for x in u):
        return " and ".join(GROUPS[x] for x in u)
    if s.family == "generated":
        g = s.params["genome"].get("universe", "")
        return GROUPS.get(g, g.replace("ca_", "Canadian ").replace("_", " "))
    return ", ".join(u[:6]) + (f" and {len(u) - 6} more" if len(u) > 6 else "")


def _months(days: int) -> str:
    return f"{round(days / 21)}-month"


# Plain names for the signal building blocks (quant/features/primitives.py); numbers in {} come from their settings.
CLUES = {"ret": "{n}-day gain", "mom_12_1": "gain over the past year, ignoring the last month",
         "mom_blend": "3, 6 and 12-month gains combined", "ma_ratio": "distance above the {n}-day average price",
         "ma_cross": "{fast}-day average price compared with the {slow}-day one", "rsi": "{n}-day RSI (a 0 to 100 speed gauge)",
         "boll_z": "distance from the 20-day average price, in normal swings", "rvol": "jumpiness over {n} days",
         "atr_pct": "size of the daily price range", "breakout_high": "the price closes at a new {n}-day high",
         "breakout_low": "the price closes at a new {n}-day low", "ibs": "closing spot in the day's range (0 = low, 1 = high)",
         "rel_strength": "{n}-day gain compared with the market", "sector_rs": "{n}-day gain compared with its sector",
         "volume_surge": "trading volume compared with its 20-day average", "gap": "overnight price jump",
         "dist_52w_high": "closeness to the 1-year high", "dist_52w_low": "distance above the 1-year low",
         "vol_ratio": "recent jumpiness compared with the last 3 months", "drawdown": "closeness to the {n}-day peak",
         "xs_rank": "{n}-day gain ranked against similar names (0 = worst, 1 = best)", "wti_trend": "oil price compared with its 50-day average",
         "gold_trend": "gold price compared with its 50-day average", "usdcad_trend": "US dollar in Canadian dollars compared with its 50-day average",
         "tsx_trend": "Canadian market compared with its 50-day average", "goc_slope": "gap between Canada's 10-year and 2-year rates",
         "us_slope": "gap between US 10-year and 2-year rates", "credit_spread": "extra interest risky US companies pay",
         "us10y_chg": "20-day change in the US 10-year rate", "vix": "VIX, the market's fear gauge",
         "vix_term": "fear now compared with fear three months out", "spy_trend": "the S&P 500 is above its 200-day average",
         "xiu_trend": "the Canadian market is above its 200-day average", "credit_trend": "risky company bonds compared with safe ones",
         "regime": "our calm-or-stressed market score", "tom": "the month is turning", "pre_holiday": "the next session is the last before a holiday",
         "december": "it is the second half of December", "monday": "the next session is a Monday", "event_soon": "a big economic event is a day away"}
WHY = {"Trends persist": "Investors react slowly to news and then pile in, so trends tend to last.",
       "Short-term overreactions": "Rushed selling pushes prices too far, and they tend to come back.",
       "Low-risk assets": "Many investors overpay for exciting assets, so calm ones give more return for their risk.",
       "Breakouts": "A new high often means new information is still being priced in.",
       "Cross-asset": "Commodities, rates and currencies often move first, and stocks follow.",
       "Predictable flows": "Money arrives on a schedule, such as pensions at month-end, and leaves patterns."}


def clue(key: str) -> str:
    from quant.features.primitives import by_key

    p = by_key(key)
    return CLUES[p.name].format(**p.params) if p.name in CLUES else p.desc


def title(s) -> str:
    """A readable name: the library's names for generated rules and pair baskets are codes."""
    if s.family == "generated":
        g = s.params["genome"]
        return f"Computer-found rule: {clue(g['rank_key'] if g['kind'] == 'rank' else g['conds'][0][0]).split(' (')[0]}"
    if s.family in ("pairs", "pairs_ls"):
        return f"Near-twin pairs: {_basket(s.params)}"
    if s.family in ("pair", "pair_ls"):
        return "Near-twins: " + s.params["pair"].replace("/", " and ")
    return s.name.replace(" [walk-forward]", "")


def _basket(p) -> str:
    b = p.get("basket", "core")
    return "similar funds" if b == "etf" else b.replace("us_", "US ").replace("ca_", "Canadian ").replace("consumer_other", "consumer and other").replace("_", " ")


AGAIN = "Then it waits for a fresh signal."  # after a stop, the entry must switch off first (D-064)
CALM = "Calmer ones get a bigger slice, jumpier ones a smaller slice."


def _trend_ma(s, p):
    return (f"Two average prices for each of {_universe(s)}: the last {p['fast']} days and the last {p['slow']} days.",
            f"The {p['fast']}-day average climbs above the {p['slow']}-day average, a sign of an uptrend.",
            f"Up to {p.get('max_pos', 8)} at a time. {CALM}",
            f"The averages cross back, or the price falls {p['atr_k']:g} normal daily ranges below the buy price. {AGAIN}",
            "Investors react slowly to news and then pile in, so trends tend to last for months.")


def _donchian(s, p):
    return (f"The highest and lowest prices of the last few weeks for {_universe(s)}.",
            f"The price closes above its highest level of the last {p['n_entry']} days: a breakout.",
            f"Up to 8 at a time. {CALM}",
            f"It drops below its {p['n_exit']}-day low, or {p['atr_k']:g} normal daily ranges below the buy price. {AGAIN}",
            "A new high often means new information is still being priced in.")


def _tsmom(s, p):
    return (f"How much each of {_universe(s)} has gained over the past {round(p['lookback'] / 21)} months, ignoring the latest month.",
            "Once a month, buy the ones that are up.", f"Up to {p['max_pos']} at a time. {CALM}",
            "At the next monthly check, if it is no longer up.",
            "Winners tend to keep drifting up for months because money moves slowly.")


def _xs_momentum(s, p):
    return ("The 3, 6 and 12-month gains of the sector funds, ignoring the latest month.",
            f"Every week, buy the {p['top_n']} strongest sectors, but only those that are actually up.",
            f"Equal slices of 1/{p['top_n']}. Empty slots stay in cash.",
            "At a weekly check, when a sector drops out of the leaders.",
            "Good news for an industry spreads slowly from stock to stock.")


def _rsi2(s, p):
    return (f"{_up(_universe(s))} that are in a long uptrend (above their 200-day average).",
            f"A sharp 2 to 3 day drop: the 2-day RSI, a 0 to 100 speed gauge, falls below {p['thr']}.",
            f"Up to {p['max_pos']} equal slices.",
            f"The price recovers above its 5-day average, or after {p['max_hold']} days. {AGAIN}",
            "In an uptrend, sudden dips are often rushed selling that bounces back.")


def _ibs(s, p):
    return (f"Where each of {_universe(s)} closed within its range for the day.",
            f"It closed in the bottom {p['thr']:.0%} of the day's range.", f"Up to {p['max_pos']} equal slices.",
            f"It closes in the top 20% of its range, or after 3 days. {AGAIN}",
            "Heavy selling into the close often reverses the next day.")


def _boll_z(s, p):
    return (f"How far {_universe(s)} have moved from their 20-day average price.",
            f"The price is more than {p['z']:g} normal swings below that average, but still in a long uptrend.",
            f"Up to {p['max_pos']} equal slices.", f"The price is back at its average, or after 10 days. {AGAIN}",
            "Good companies that dip too far, too fast tend to snap back.")


def _reversal(s, p):
    return (f"The past week's return of {_universe(s)}.", f"Every week, buy from the worst {p['quantile']:.0%}.",
            f"Up to {p['max_pos']} equal slices.", "At the next weekly check, once it is no longer among the worst.",
            "Stocks pushed down by rushed selling often bounce the week after.")


def _pairs(s, p):
    two = (p["pair"].replace("/", " and ") if p.get("pair") else
           f"Pairs of near-twins ({_basket(p)})")
    ls = p.get("long_short")
    return (f"{two}{' normally move' if p.get('pair') else ', that normally move'} together. Checked monthly that they still do.",
            f"The gap between them is {p['entry_z']:g} times wider than its normal swing: buy the one left behind"
            + (" and short the one that ran ahead." if ls else "."),
            "One equal slot per pair" + (", half on each side." if ls else ". Most slots sit in cash most of the time."),
            f"The gap closes to {p['exit_z']:g} normal swings, or after {p['max_hold']} days. {AGAIN}",
            "Near-twins share customers and costs, so a sudden gap is usually noise that closes.")


def _overnight(s, p):
    return (f"The clock. It trades {_universe(s)}.", "Every day at the closing bell" + (", unless markets are stressed." if p.get("regime_filter") else "."),
            "Equal slices of everything on the list.", "The next morning at the open.",
            "Historically most of the market's gain came overnight. Trading costs are the open question.")


def _calendar(s, p):
    when = {"tom": "for the last trading day of the month", "pre_holiday": "the day before a market holiday",
            "december": "in the second half of December"}[p["kind"]]
    out = {"tom": "After the third trading day of the new month.", "pre_holiday": "When the holiday session is over.",
           "december": "At the end of December."}[p["kind"]]
    why = {"tom": "Pension and payroll money arrives around month-end.", "pre_holiday": "Short sellers close their bets before holidays.",
           "december": "Tax selling ends and year-end money comes in."}[p["kind"]]
    return ("The calendar, not the price.", f"Buy {_universe(s)} {when}.", "Equal slices of everything on the list.", out, why)


def _low_vol(s, p):
    return (f"How jumpy {_universe(s)} have been over the last {p['lookback']} days.",
            f"Once a month, buy the {p['n']} calmest.", f"Equal slices of 1/{p['n']}.",
            "At the next monthly check, if it is no longer among the calmest.",
            "Many investors overpay for exciting stocks, so boring ones give more return for their risk.")


def _ca_energy(s, p):
    return ("The oil price.", f"Oil is above its {p['n']}-day average: buy the big Canadian oil producers.", CALM,
            "Oil falls below that average" + (", or markets turn stressed." if p.get("regime_filter", True) else "."),
            "Oil producers' profits follow the oil price.")


def _ca_banks(s, p):
    return ("The gap between Canada's 10-year and 2-year interest rates.",
            f"The gap is above its {p['n']}-day average: buy the five big Canadian banks.", "Equal slices.",
            "The gap falls below its average.", "Banks borrow short and lend long, so a wider gap means more profit.")


def _cad(s, p):
    return (f"The US dollar against the Canadian dollar, versus its {p['n']}-day average.",
            "Weak loonie: buy Canadian exporters. Strong loonie: buy the broad Canada fund.", "Equal slices.",
            "The currency trend flips.", "Exporters earn US dollars, so a weak loonie lifts their profits.")


def _miners(s, p):
    ry = p.get("real_yield_filter", True)
    return ("The gold price" + (" and US 10-year interest rates." if ry else "."),
            f"Gold is above its {p['n']}-day average" + (" and rates are falling" if ry else "") + ": buy the big gold miners.",
            CALM, "Either condition fails." if ry else "Gold falls below its average.",
            "Miners' costs are mostly fixed, so their profits swing more than gold itself.")


def _sector_rel(s, p):
    return (f"The {_universe(s)}, each compared with the fund of its own sector.",
            f"Its {p['lookback']}-day return lags the sector by {p['entry_z']:g} times a normal swing.",
            f"Up to {p['max_pos']} equal slices.", f"The lag shrinks to {p['exit_z']:g} normal swings, or after {p['max_hold']} days. {AGAIN}",
            "A stock that lags its sector without news was usually just sold in a hurry.")


def _dual(s, p):
    return (f"The {_months(p['lookback'])} gains of {', '.join(p['risky'])}.",
            f"Once a month, buy the best one, but only if it beat cash. Otherwise buy bonds ({p['safe']}).",
            "Everything in one fund at a time.", "At a monthly check, when another fund takes the lead.",
            "Strong markets tend to stay strong, and stepping aside avoids the worst of long falls.")


def _vol_target(s, p):
    return (f"How jumpy {s.universe[0]} has been over the last {p['lookback']} days.",
            f"Always holds {s.universe[0]}. Calm market: hold more.",
            f"Sized so its yearly swings stay near {p['target']:.0%}, reset weekly, never above 100%.",
            "Jumpy market: sell part of it.", "Storms come in clusters, but the reward for riding them out doesn't grow as fast.")


def _high52(s, p):
    return (f"How close {_universe(s)} are to their highest price of the past year.",
            f"Once a month, buy the {p['n']} closest, if within {1 - p['min_ratio']:.0%} of that high.",
            f"Equal slices of 1/{p['n']}, smaller if more are right at their high.", "At a monthly check, when others are closer to their highs.",
            "People hesitate to buy at a high, so good news gets priced in slowly and the climb continues.")


def _inverse_vol(s, p):
    return (f"How jumpy each of {len(s.universe)} funds has been over the last {p['lookback']} days: stocks, bonds and gold.",
            "Always holds all of them.", CALM, "Never fully. The slices are reset once a month.",
            "Spreading risk evenly gives a steadier ride. It's the benchmark every other strategy must beat.")


def _ml(s, p):
    return (f"{_up(_universe(s))}, described by momentum, recent dips, jumpiness and trading volume.",
            f"Every week, buy the {p['top_n']} that a machine-learning model ranks highest.", f"Equal slices of 1/{p['top_n']}.",
            "At a weekly check, when it drops out of the top ranks.",
            "Each clue is weak alone. The model learns, only from past data, how to combine them.")


def _orb(s, p):
    m = 15 * p["or_bars"]
    return (f"The high and low of the first {m} minutes of the day, for {_universe(s)}.",
            f"A 15-minute bar closes above that first {m}-minute high.", "Equal slices. Only during the day.",
            "It falls back below the opening low, otherwise at the close.",
            "A clean break shows buyers aren't finished, and that often lasts into the afternoon.")


def _vwap(s, p):
    return (f"The day's average traded price (VWAP), for {_universe(s)}.", "The price climbs back above it after being below.",
            "Equal slices. Only during the day.", "It falls below the average again, otherwise at the close.",
            "Big buyers measure themselves against this average, so crossing it can mean they stepped in.")


def _gap(s, p):
    return (f"The jump between yesterday's close and today's open, for {_universe(s)}.",
            f"It opens {p['gap_min']:.2%} or more lower: buy after the first 15 minutes.", "Equal slices. One trade a day at most.",
            "By 3:45 pm the same day.", "Big drops at the open are often overreactions that partly heal during the day.")


def _imom(s, p):
    return (f"How {_universe(s)} moved from yesterday's close through the early morning.", "It is up strongly: buy in the afternoon.",
            "Equal slices. Only during the day.", "By 3:45 pm the same day.",
            "Investors who act late on overnight news push the market the same way again.")


def _cond(c) -> str:
    """One entry condition of a generated rule, in words."""
    from quant.features.primitives import by_key

    p, above, th, name = by_key(c[0]), c[1] == ">", float(c[2]), clue(c[0]).split(" (")[0]
    if p.kind == "flag":
        return name if above else f"not true that {name}"
    level = f"{th:g}"
    if p.kind == "z":
        level = "its one-year average"
        if th:
            level = f"{abs(th):g} normal swing{'s' if abs(th) != 1 else ''} {'above' if th > 0 else 'below'} " + level
        return f"the {name} is {'higher' if above else 'lower'} than {level}"
    return f"the {name} is {'above' if above else 'below'} {level}"


def _generated(s, p):
    from quant.features.primitives import by_key
    from quant.generator.generator import Genome, has_stop, shares_ties

    g = Genome(**p["genome"])
    lead = by_key(g.rank_key if g.kind == "rank" else g.conds[0][0])
    main = clue(lead.key).split(" (")[0]
    conds = " and ".join(_cond(c) for c in g.conds)
    if g.kind == "rank":
        buy = (f"{g.rebalance.capitalize()}, buy the {g.max_pos} with the {'highest' if g.rank_dir > 0 else 'lowest'} {main}"
               + (f", but only if {conds}" if conds else ""))
        sell = f"At a {g.rebalance} check, when it drops out of the top {g.max_pos}."
    else:
        buy, out = _up(conds), []
        if g.exit_opposite:
            out.append("that stops being true" if len(g.conds) == 1 else "the first condition stops being true")
        if g.time_stop:
            out.append(f"{g.time_stop} days have passed")
        if g.atr_k:
            out.append(f"it falls {g.atr_k:g} normal daily ranges below the buy price")
        if g.trail:
            out.append(f"it falls {g.trail:.0%} from its peak")
        sell = "When " + ", or ".join(out) + "." if out else "It keeps holding."
        if has_stop(g):
            sell += " " + AGAIN
    filt = {"not_risk_off": " Stays in cash when markets are stressed.",
            "bench_up": " Only while the S&P 500 is above its 200-day average."}.get(g.filt, "")
    return (f"{_up(_universe(s))}. A computer search found this rule. Its main clue: {clue(lead.key)}.", buy + "." + filt,
            (f"All that qualify; more than {g.max_pos} means smaller slices. " if shares_ties(g) else f"Up to {g.max_pos} at a time. ") + (CALM if g.sizing == "invvol" else "Equal slices."), sell,
            next((v for k, v in WHY.items() if lead.intuition.startswith(k)), lead.intuition))


EXPLAIN = {"trend_ma": _trend_ma, "donchian": _donchian, "tsmom": _tsmom, "xs_momentum": _xs_momentum, "rsi2": _rsi2, "ibs": _ibs,
           "boll_z": _boll_z, "reversal_5d": _reversal, "pairs": _pairs, "pairs_ls": _pairs, "pair": _pairs, "pair_ls": _pairs,
           "overnight": _overnight, "calendar": _calendar, "low_vol": _low_vol, "ca_energy_wti": _ca_energy, "ca_banks_curve": _ca_banks,
           "ca_cad_regime": _cad, "ca_gold_miners": _miners, "sector_rel": _sector_rel, "dual_momentum": _dual,
           "vol_target": _vol_target, "high52": _high52, "inverse_vol": _inverse_vol, "ml_ranker": _ml, "intraday_orb": _orb,
           "intraday_vwap": _vwap, "intraday_gap": _gap, "intraday_imom": _imom, "generated": _generated}


def steps(s) -> dict[str, str]:
    """{"Looks at", "Buys when", "How much", "Sells when", "Why it might work"} for one strategy."""
    return dict(zip(("Looks at", "Buys when", "How much", "Sells when", "Why it might work"), EXPLAIN[s.family](s, s.params), strict=True))
