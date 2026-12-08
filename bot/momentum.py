"""Modo momentum: "zona de ruido" (Zarattini, Aziz y Barbon, 2024) + filtro que aprende de aciertos y errores.

Reglas (SPY, velas de 5 min):
- σ(t) = movimiento medio |cierre(t)/apertura − 1| a esa hora en los últimos 14 días.
- Bandas: máx(apertura, cierre de ayer)·(1+σ) y mín(apertura, cierre de ayer)·(1−σ).
- Solo se mira a las 10:00, 10:30, …, 15:30 (los primeros 30 min se ignoran).
- Si el precio sale de la zona: largo o corto. Stop dinámico: banda o VWAP (lo más cercano a favor).
- Todo se cierra al cierre del día.
- Filtro: una regresión logística, reentrenada cada mes con TODAS las rupturas pasadas y su resultado,
  estima la probabilidad de que esta ruptura acabe en ganancia. Solo se opera si es ≥ 0,35.
- Capital compuesto: empieza con 1.000 € y cada día opera con lo que tenía al cierre del anterior, a 5x.

Validado en research/noise_meta.py (ver research/NOTAS.md).
"""
import math
from datetime import datetime

from . import config as C
from .data import ET, et_date

LEV = 5.0          # apalancamiento máximo
VOL_K = 0.05       # apalancamiento del día = min(LEV, VOL_K / volatilidad diaria de 14 días): 5x si ≤ 1 %
VOL_FROM = "2026-12-14"   # desde esta fecha se ajusta a la volatilidad (antes: 5x fijo). Ver research/NOTAS.md
START_CAPITAL = 1000.0
THR = 0.35
LOOKBACK = 14
HALF = C.HALF_SPREAD_SPY
HALF_FRAC = None   # solo investigación: medio spread como fracción del precio (en vivo se usa HALF)
CHECKS = list(range(30, 390, 30))      # minutos desde las 9:30 (fin de vela): 10:00 … 15:30
SLOTS = list(range(5, 395, 5))         # fin de cada vela de 5 min
MARGIN_STOP = 0.5
LOGIT_C = 0.1
FEATS = ["lado", "minuto", "sigma_rel", "ruptura", "gap", "volatilidad", "ayer", "tendencia_5d",
         "vix", "vix_cambio", "vs_vwap", "n_entrada", "dia_semana", "primeros_30", "mov_dia"]
LABELS = {
    "lado": "Largo (+) / corto (−)", "minuto": "Hora de la ruptura", "sigma_rel": "Tamaño de la zona de ruido",
    "ruptura": "Fuerza de la ruptura", "gap": "Gap a favor", "volatilidad": "Volatilidad 14 días",
    "ayer": "Día anterior a favor", "tendencia_5d": "Tendencia 5 días a favor", "vix": "VIX",
    "vix_cambio": "Cambio del VIX", "vs_vwap": "Distancia al VWAP", "n_entrada": "Nº de entrada del día",
    "dia_semana": "Día de la semana", "primeros_30": "Primeros 30 min a favor", "mov_dia": "Movimiento del día a favor",
}


# ------------------------------------------------------------------ regresión logística (Python puro)
def _solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        piv = M[c][c] if abs(M[c][c]) > 1e-12 else 1e-12
        for r in range(n):
            if r != c:
                f = M[r][c] / piv
                if f:
                    for k in range(c, n + 1):
                        M[r][k] -= f * M[c][k]
    return [M[i][n] / (M[i][i] if abs(M[i][i]) > 1e-12 else 1e-12) for i in range(n)]


def fit_logit(X, y, C_=LOGIT_C, iters=25):
    """Igual que StandardScaler + LogisticRegression(C) de scikit-learn (Newton)."""
    n, d = len(X), len(X[0])
    mu = [sum(r[j] for r in X) / n for j in range(d)]
    sd = [math.sqrt(sum((r[j] - mu[j]) ** 2 for r in X) / n) or 1.0 for j in range(d)]
    Z = [[(r[j] - mu[j]) / sd[j] for j in range(d)] + [1.0] for r in X]
    w = [0.0] * (d + 1)
    for _ in range(iters):
        g = [0.0] * (d + 1)
        H = [[0.0] * (d + 1) for _ in range(d + 1)]
        for z, t in zip(Z, y):
            s = sum(a * b for a, b in zip(w, z))
            p = 1 / (1 + math.exp(-max(-30, min(30, s))))
            e = C_ * (p - t); q = C_ * p * (1 - p)
            for i in range(d + 1):
                g[i] += e * z[i]
                qi = q * z[i]
                Hi = H[i]
                for k in range(i, d + 1):
                    Hi[k] += qi * z[k]
        for i in range(d):
            g[i] += w[i]; H[i][i] += 1.0
        for i in range(d + 1):
            for k in range(i):
                H[i][k] = H[k][i]
        step = _solve(H, g)
        w = [a - b for a, b in zip(w, step)]
        if max(abs(s) for s in step) < 1e-7:
            break
    return {"mu": mu, "sd": sd, "w": w[:d], "b": w[d]}


def prob(model, x):
    if not model:
        return None
    s = model["b"] + sum(w * (v - m) / s_ for w, v, m, s_ in zip(model["w"], x, model["mu"], model["sd"]))
    return 1 / (1 + math.exp(-max(-30, min(30, s))))


# ------------------------------------------------------------------ perfiles diarios
def slot_closes(day_bars, open_t):
    """Cierre en cada fin de vela (relleno hacia delante si falta una vela)."""
    by = {}
    for b in day_bars:
        by[int((b["t"] + 300 - open_t) // 60)] = b
    out, last = {}, None
    for s in SLOTS:
        if s in by:
            last = by[s]["c"]
        if last is not None:
            out[s] = last
    return out


def profile(day_bars, open_t):
    sc = slot_closes(day_bars, open_t)
    o = day_bars[0]["o"]
    return {"date": et_date(day_bars[0]["t"]), "o": o, "c": sc[max(sc)],
            "moves": {str(s): abs(v / o - 1) for s, v in sc.items()}}


def day_context(prof, vix_prev, vix_prev2):
    """Lo que se sabe antes de abrir: cierre de ayer, σ por hora, volatilidad, tendencia, VIX."""
    if len(prof) < LOOKBACK + 6:
        return None
    last = prof[-LOOKBACK:]
    sigma = {}
    for s in SLOTS:
        vals = [p["moves"].get(str(s)) for p in last]
        if all(v is not None for v in vals):
            sigma[s] = sum(vals) / LOOKBACK
    closes = [p["c"] for p in prof[-(LOOKBACK + 6):]]
    rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
    r14 = rets[-LOOKBACK:]
    m = sum(r14) / len(r14)
    vol14 = math.sqrt(sum((r - m) ** 2 for r in r14) / (len(r14) - 1))
    return {"p": closes[-1], "sigma": sigma, "vol14": vol14, "dret_prev": rets[-1],
            "tend5": closes[-1] / closes[-6] - 1, "vix": vix_prev,
            "vix_ch": (vix_prev / vix_prev2 - 1) if vix_prev and vix_prev2 else 0.0}


# ------------------------------------------------------------------ día de trading
def day_lev(date, ctx):
    """Apalancamiento del día: fijo hasta VOL_FROM; después, menor cuanto más volátil ha estado el mercado."""
    if VOL_FROM and date >= VOL_FROM:
        return round(min(LEV, VOL_K / max(ctx["vol14"], 1e-4)), 3)
    return LEV


def new_day(date, open_t, ctx, capital):
    return {"date": date, "open_t": open_t, "lev": day_lev(date, ctx), "ctx": {k: v for k, v in ctx.items() if k != "sigma"},
            "sigma": {str(k): v for k, v in ctx["sigma"].items()}, "o": None, "start": capital, "cash": capital,
            "base": None, "real": None, "n_ent": 0, "done": [], "pv": 0.0, "vv": 0.0, "seen": 0,
            "closes": {}, "trades": [], "breakouts": [], "settled": False, "bars": []}


def _features(d, side, slot, price, band, vwap, s):
    cx = d["ctx"]; o, vol = d["o"], cx["vol14"]
    first30 = d["closes"].get("30", price) / o - 1
    dow = datetime.fromtimestamp(d["open_t"], ET).weekday()
    return [side, slot, s / vol, side * (price / band - 1) / max(s, 1e-6), (o / cx["p"] - 1) / vol * side,
            vol * 100, cx["dret_prev"] / vol * side, cx["tend5"] / vol * side, cx["vix"] or 0.0, cx["vix_ch"],
            side * (price / vwap - 1) / max(s, 1e-6), d["n_ent"], dow, first30 / vol * side,
            side * (price / o - 1) / vol]


def _h(price):
    return price * HALF_FRAC if HALF_FRAC else HALF


def _close_real(d, price, t, reason):
    r = d["real"]
    ex = price - r["side"] * _h(price)
    pnl = r["side"] * r["qty"] * (ex - r["entry"])
    d["cash"] += pnl
    fx = d.get("fx", 1.0)
    d["trades"].append({"date": d["date"], "side": "long" if r["side"] > 0 else "short", "entry_t": r["t"],
                        "entry": round(r["entry"], 4), "exit_t": t, "exit": round(ex, 4),
                        "pnl_eur": round(pnl / fx, 4), "ret_pct": round(100 * pnl / r["eq0"], 3),
                        "reason": reason, "p": r["p"], "lev": d.get("lev", LEV)})
    d["real"] = None


# Reglas de salida (validadas en research/; ver NOTAS.md)
EXIT = {
    "trail": "vwap_band",   # stop dinámico: "vwap_band" (máx/mín de banda y VWAP), "band" o "none"
    "trail_every": 30,      # 30 = se revisa a HH:00/HH:30; 5 = en cada vela de 5 min
    "sl_k": 0.0,            # stop loss fijo a k·σ de la entrada (0 = sin stop fijo), tocado dentro de la vela
    "tp_k": 0.0,            # take profit a k·σ de la entrada (0 = sin take profit)
}


def _exit_base(d, price, t_end, reason):
    base = d["base"]
    sd = base["side"]
    base["ret"] = sd * ((price - sd * _h(price)) - base["e"]) / base["e"]
    base["reason"] = reason
    d["done"].append(base)
    d["base"] = None
    if d["real"]:
        _close_real(d, price, t_end, reason)


def _trail_hit(d, base, slot, price, vwap):
    s = d["sigma"].get(str(slot))
    if s is None or EXIT["trail"] == "none":
        return False
    o, p = d["o"], d["ctx"]["p"]
    ub, lb = max(o, p) * (1 + s), min(o, p) * (1 - s)
    sd = base["side"]
    if EXIT["trail"] == "band":
        st = ub if sd > 0 else lb
    else:
        st = max(ub, vwap) if sd > 0 else min(lb, vwap)
    return (price - st) * sd < 0


def process_bar(d, b, model):
    """Procesa una vela de 5 min cerrada (en orden). Las entradas solo se deciden a HH:00 y HH:30."""
    if d["o"] is None:
        d["o"] = b["o"]
    slot = int((b["t"] + 300 - d["open_t"]) // 60)
    d["bars"].append([b["t"], round(b["o"], 3), round(b["h"], 3), round(b["l"], 3), round(b["c"], 3)])
    tp = (b["h"] + b["l"] + b["c"]) / 3
    d["pv"] += tp * b["v"]; d["vv"] += b["v"]
    d["closes"][str(slot)] = b["c"]
    t_end = b["t"] + 300
    price = b["c"]
    vwap = d["pv"] / d["vv"] if d["vv"] > 0 else price
    r = d["real"]
    if r:  # cierre forzoso por margen (pérdida del 50 % del capital)
        liq = r["entry"] * (1 - r["side"] * MARGIN_STOP / d.get("lev", LEV))
        if (b["l"] <= liq) if r["side"] > 0 else (b["h"] >= liq):
            _close_real(d, liq, t_end, "margen")
    base = d["base"]
    if base and base["t"] < t_end:
        sd = base["side"]
        # stop loss / take profit fijos, tocados dentro de la vela (si se tocan ambos, se asume el stop)
        if base.get("sl") is not None:
            if (b["o"] - base["sl"]) * sd <= 0:
                return _exit_base(d, b["o"], t_end, "stop_loss") or _entries(d, b, model, slot, price, vwap, t_end)
            if ((b["l"] if sd > 0 else b["h"]) - base["sl"]) * sd <= 0:
                _exit_base(d, base["sl"], t_end, "stop_loss")
        if d["base"] and base.get("tp") is not None:
            if (b["o"] - base["tp"]) * sd >= 0:
                _exit_base(d, b["o"], t_end, "take_profit")
            elif ((b["h"] if sd > 0 else b["l"]) - base["tp"]) * sd >= 0:
                _exit_base(d, base["tp"], t_end, "take_profit")
        if d["base"] and EXIT["trail_every"] == 5 and slot < 390 and _trail_hit(d, d["base"], slot, price, vwap):
            _exit_base(d, price, t_end, "stop_vwap_banda")
    _entries(d, b, model, slot, price, vwap, t_end)


def _entries(d, b, model, slot, price, vwap, t_end):
    if slot not in CHECKS or str(slot) not in d["sigma"]:
        return
    s = d["sigma"][str(slot)]
    o, p = d["o"], d["ctx"]["p"]
    ub, lb = max(o, p) * (1 + s), min(o, p) * (1 - s)
    base = d["base"]
    if base and EXIT["trail_every"] == 30 and base["t"] < t_end and _trail_hit(d, base, slot, price, vwap):
        _exit_base(d, price, t_end, "stop_vwap_banda")
    if d["base"] is None:
        sd = 1 if price > ub else (-1 if price < lb else 0)
        if sd:
            band = ub if sd > 0 else lb
            x = _features(d, sd, slot, price, band, vwap, s)
            pr = prob(model, x)
            take = pr is None or pr >= THR
            e = price + sd * _h(price)
            d["base"] = {"side": sd, "e": e, "x": [round(v, 6) for v in x], "p": pr, "t": t_end,
                         "sl": (price - sd * EXIT["sl_k"] * s * price) if EXIT["sl_k"] > 0 else None,
                         "tp": (price + sd * EXIT["tp_k"] * s * price) if EXIT["tp_k"] > 0 else None}
            d["n_ent"] += 1
            d["breakouts"].append({"t": t_end, "side": sd, "p": None if pr is None else round(pr, 4),
                                   "tomada": take, "price": round(price, 3)})
            if take and d["real"] is None:
                d["real"] = {"side": sd, "entry": e, "qty": d["cash"] * d.get("lev", LEV) / e, "t": t_end,
                             "p": None if pr is None else round(pr, 4), "eq0": d["cash"]}


def settle(d, last_close, t_close):
    if d["base"]:
        base = d["base"]
        base["ret"] = base["side"] * ((last_close - base["side"] * _h(last_close)) - base["e"]) / base["e"]
        d["done"].append(base); d["base"] = None
    if d["real"]:
        _close_real(d, last_close, t_close, "cierre_dia")
    d["settled"] = True
    rows = [[b["x"], b["ret"], d["date"]] for b in d["done"]]
    fx = d.get("fx", 1.0)
    summ = {"date": d["date"], "start_eur": round(d["start"], 4), "end_eur": round(d["cash"], 4),
            "pnl_eur": round(d["cash"] - d["start"], 4), "ret_pct": round(100 * (d["cash"] / d["start"] - 1), 4),
            "n_trades": len(d["trades"]), "wins": sum(1 for t in d["trades"] if t["pnl_eur"] > 0),
            "breakouts": len(d["breakouts"]), "taken": sum(1 for x in d["breakouts"] if x["tomada"]),
            "base_ret_pct": round(100 * d.get("lev", LEV) * sum(r[1] for r in rows), 4), "fx": fx,
            "lev": d.get("lev", LEV), "spy_close": round(last_close, 4),
            "spy_ret_pct": round(100 * (last_close / d["ctx"]["p"] - 1), 4)}
    return summ, rows


def train(rows, before_date):
    """Reentrena con todas las rupturas anteriores a `before_date` (AAAA-MM-DD)."""
    data = [r for r in rows if r[2] < before_date]
    if len(data) < 100:
        return None
    m = fit_logit([r[0] for r in data], [1 if r[1] > 0 else 0 for r in data])
    m["trained_for"] = before_date[:7]
    m["n"] = len(data)
    m["win_rate"] = round(sum(1 for r in data if r[1] > 0) / len(data), 4)
    return m


# ------------------------------------------------------------------ repetición histórica (calentamiento)
def replay(days, vix, walk_start="2021-01", capital=START_CAPITAL, log=None, rows_init=None):
    """days: lista ordenada de (fecha, velas RTH del día); vix: {fecha: cierre}.

    Recorre la historia exactamente como en vivo: reentreno mensual con las rupturas anteriores,
    filtro, capital compuesto. Devuelve (resúmenes diarios, operaciones, filas de aprendizaje, perfiles, modelo).
    """
    vdates = sorted(vix)
    prof, rows, summaries, trades = [], list(rows_init or []), [], []
    model, month = None, None
    import bisect
    for date, bars in days:
        if len(bars) < 75:
            continue
        open_t = int(datetime.fromisoformat(date).replace(hour=9, minute=30, tzinfo=ET).timestamp())
        k = bisect.bisect_left(vdates, date)
        vp = vix[vdates[k - 1]] if k >= 1 else None
        vp2 = vix[vdates[k - 2]] if k >= 2 else None
        ctx = day_context(prof, vp, vp2)
        if ctx:
            if date[:7] != month:
                month = date[:7]
                if month >= walk_start:
                    model = train(rows, month + "-01")
            d = new_day(date, open_t, ctx, capital)
            for b in bars:
                process_bar(d, b, model)
            summ, new_rows = settle(d, bars[-1]["c"], bars[-1]["t"] + 300)
            rows.extend(new_rows)
            capital = d["cash"]
            summaries.append(summ); trades.extend(d["trades"])
            if log and len(summaries) % 250 == 0:
                log(f"{date}: capital {capital:.0f} €")
        prof.append(profile(bars, open_t))
        prof = prof[-(LOOKBACK + 10):]
    final = train(rows, "9999-12-31")
    return summaries, trades, rows, prof, final
