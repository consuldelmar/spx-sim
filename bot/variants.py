"""Versiones del modo conservador que compiten en el torneo (bot/torneo.py).

Todas usan el mismo gestor de operaciones (stop loss, take profit, stop dinámico, umbral y
coste) y el mismo ajuste nocturno de parámetros; solo cambia de dónde sale la señal.
La versión que opera en vivo se guarda en state["variant"] ("actual" si no hay ninguna).
"""
import math

VARIANTS = {
    "actual":   {"nombre": "Modelo actual (13 señales)", "signal": "modelo"},
    "velas":    {"nombre": "Modelo + patrones de velas", "signal": "modelo", "features": "velas"},
    "inverso":  {"nombre": "Modelo al revés", "signal": "inverso"},
    "regimen":  {"nombre": "Modelo solo en buena racha", "signal": "regimen"},
    "vwap":     {"nombre": "Vuelta al VWAP", "signal": "vwap"},
    "apertura": {"nombre": "Ruptura de la primera media hora", "signal": "apertura"},
    "cierre":   {"nombre": "Solo reversión de cierre", "signal": "modelo", "intradia": False, "eod_siempre": True},
}
ACC_WINDOW = 300   # "buena racha": aciertos del modelo en sus últimas 300 predicciones resueltas…
ACC_MIN = 0.52     # …por encima del 52 %
CANDLE_NAMES = ["cuerpo", "mecha_sup", "mecha_inf", "envolvente", "interior", "racha", "pos_rango_dia", "expansion"]


def get(state):
    return VARIANTS.get((state or {}).get("variant") or "actual", VARIANTS["actual"])


def vwap_today(ctx, day_start):
    bs = ctx[day_start:]
    if not bs:
        return None
    num = den = 0.0
    for b in bs:
        v = b.get("v") or 0.0
        num += (b["h"] + b["l"] + b["c"]) / 3 * v
        den += v
    if den <= 0:
        return sum((b["h"] + b["l"] + b["c"]) / 3 for b in bs) / len(bs)
    return num / den


def signal(kind, pm, ctx, day_start, price, atr, state):
    """Probabilidad de subida que usa el gestor de operaciones (0,5 = no hacer nada)."""
    if kind == "modelo":
        return pm
    if kind == "inverso":
        return 1.0 - pm
    if kind == "regimen":
        h = state.get("acc_hist", [])
        if len(h) >= 100:
            w = h[-ACC_WINDOW:]
            if sum(w) / len(w) < ACC_MIN:
                return 0.5
        return pm
    if not atr or atr <= 0:
        return 0.5
    if kind == "vwap":  # lejos del VWAP → apuesta por la vuelta
        vw = vwap_today(ctx, day_start)
        if vw is None:
            return 0.5
        return 0.5 - 0.5 * math.tanh((price - vw) / atr / 6)
    if kind == "apertura":  # fuera del rango de los primeros 30 min → a favor de la ruptura
        first = ctx[day_start:day_start + 6]
        if len(first) < 6 or len(ctx) - day_start <= 6:
            return 0.5
        hi, lo = max(b["h"] for b in first), min(b["l"] for b in first)
        if price > hi:
            return 0.5 + 0.5 * math.tanh((price - hi) / atr / 3)
        if price < lo:
            return 0.5 - 0.5 * math.tanh((lo - price) / atr / 3)
        return 0.5
    return pm


def candles(ctx, day_start, atr):
    """8 señales de forma de las velas de hoy (para la versión "velas")."""
    bs = ctx[day_start:]
    if len(bs) < 2 or not atr:
        return [0.0] * len(CANDLE_NAMES)
    b, p = bs[-1], bs[-2]
    rng = max(b["h"] - b["l"], 1e-9)
    body = (b["c"] - b["o"]) / rng
    up = (b["h"] - max(b["o"], b["c"])) / rng
    dn = (min(b["o"], b["c"]) - b["l"]) / rng
    eng = 0.0
    if (abs(b["c"] - b["o"]) > abs(p["c"] - p["o"]) and max(b["o"], b["c"]) >= max(p["o"], p["c"])
            and min(b["o"], b["c"]) <= min(p["o"], p["c"])):
        eng = 1.0 if b["c"] > b["o"] else -1.0
    inside = 1.0 if (b["h"] <= p["h"] and b["l"] >= p["l"]) else 0.0
    run = 0
    for x in reversed(bs):
        s = 1 if x["c"] > x["o"] else (-1 if x["c"] < x["o"] else 0)
        if s == 0 or (run and (s > 0) != (run > 0)):
            break
        run += s
    hi, lo = max(x["h"] for x in bs), min(x["l"] for x in bs)
    pos = ((b["c"] - lo) / (hi - lo) - 0.5) if hi > lo else 0.0
    exp = max(-1.0, min(3.0, rng / atr - 1))
    return [round(v, 4) for v in (body, up, dn, eng, inside, max(-5, min(5, run)) / 5, pos, exp)]
