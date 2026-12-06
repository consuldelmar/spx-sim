"""Señales (variables) que mira el agente. Todas normalizadas aprox. a [-1, 1].

El modelo aprende el peso de cada una, incluido el signo: si el gap de apertura
tiende a cerrarse, su peso acabará siendo negativo; si tiende a continuar, positivo.
"""
import math

NAMES = [
    "tend_diaria", "pendiente_diaria", "ret_ayer", "gap_apertura", "mov_dia",
    "vs_vwap", "momento_15m", "ema_9_21", "rsi_14", "pos_rango_dia",
    "vs_rango_ayer", "hora_dia", "empuje_volumen",
]
LABELS = {
    "tend_diaria": "Precio vs media 20 días",
    "pendiente_diaria": "Media 5d vs media 20d",
    "ret_ayer": "Resultado de ayer",
    "gap_apertura": "Apertura vs cierre anterior",
    "mov_dia": "Movimiento desde apertura",
    "vs_vwap": "Precio vs VWAP",
    "momento_15m": "Impulso últimos 15 min",
    "ema_9_21": "Cruce EMA 9/21 (5 min)",
    "rsi_14": "RSI 14 (5 min)",
    "pos_rango_dia": "Posición en rango del día",
    "vs_rango_ayer": "Precio vs máx/mín de ayer",
    "hora_dia": "Momento de la sesión",
    "empuje_volumen": "Volumen anómalo × dirección",
    "reversion_cierre": "Reversión de final de sesión",
}
N = len(NAMES)
WIN = 60  # velas usadas para indicadores intradía


def _clip(x, a=1.0):
    return -a if x < -a else (a if x > a else x)


def ema_last(vals, n):
    if not vals:
        return 0.0
    k = 2.0 / (n + 1)
    e = vals[0]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
    return e


def rsi_last(closes, n=14):
    if len(closes) < n + 1:
        return 50.0
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0); losses += max(-d, 0)
    ag, al = gains / n, losses / n
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
    if al == 0:
        return 100.0 if ag > 0 else 50.0
    return 100 - 100 / (1 + ag / al)


def atr_intraday(bars, day_start, n=14):
    """ATR de velas de 5 min (sin contar el hueco nocturno)."""
    lo = max(0, len(bars) - n)
    trs = []
    for i in range(lo, len(bars)):
        b = bars[i]
        tr = b["h"] - b["l"]
        if i > 0 and i != day_start:
            pc = bars[i - 1]["c"]
            tr = max(tr, abs(b["h"] - pc), abs(b["l"] - pc))
        trs.append(tr)
    a = sum(trs) / len(trs) if trs else 0.0
    ref = bars[-1]["c"] if bars else 1.0
    return max(a, ref * 0.0003)


def atr_daily(daily, n=14):
    d = daily[-(n + 1):]
    trs = []
    for i in range(1, len(d)):
        pc = d[i - 1]["c"]
        trs.append(max(d[i]["h"] - d[i]["l"], abs(d[i]["h"] - pc), abs(d[i]["l"] - pc)))
    if not trs:
        return d[-1]["c"] * 0.01 if d else 1.0
    return sum(trs) / len(trs)


def compute(daily, bars, day_start, price, t, open_t, close_t):
    """Vector de señales en el instante t con precio `price`.

    daily: velas diarias de días ANTERIORES (la última = ayer)
    bars: velas de 5 min completas hasta ahora (incluye días previos para calentar)
    day_start: índice en `bars` de la primera vela de hoy
    Devuelve (x, atr5) o (None, None) si aún no hay datos suficientes.
    """
    if len(daily) < 3 or day_start >= len(bars):
        return None, None
    today = bars[day_start:]
    win = bars[max(0, len(bars) - WIN):]
    win_start = day_start - max(0, len(bars) - WIN)
    atr5 = atr_intraday(win, win_start)
    atrd = atr_daily(daily)
    y = daily[-1]
    closes_d = [d["c"] for d in daily[-20:]]
    sma20 = sum(closes_d) / len(closes_d)
    sma5 = sum(closes_d[-5:]) / len(closes_d[-5:])
    day_open = today[0]["o"]

    x = [0.0] * N
    x[0] = math.tanh((price - sma20) / (2 * atrd))
    x[1] = math.tanh((sma5 - sma20) / atrd)
    x[2] = math.tanh((y["c"] - daily[-2]["c"]) / atrd)
    x[3] = math.tanh(2 * (day_open - y["c"]) / atrd)
    x[4] = math.tanh(2 * (price - day_open) / atrd)

    pv = sum(((b["h"] + b["l"] + b["c"]) / 3) * b["v"] for b in today)
    vv = sum(b["v"] for b in today)
    vwap = pv / vv if vv > 0 else day_open
    x[5] = math.tanh((price - vwap) / (3 * atr5))

    ref = bars[-4]["c"] if len(bars) >= 4 else bars[0]["o"]
    x[6] = math.tanh((price - ref) / (2 * atr5))

    closes = [b["c"] for b in win[:-1]] + [price]
    x[7] = math.tanh((ema_last(closes, 9) - ema_last(closes, 21)) / atr5)
    x[8] = (rsi_last(closes, 14) - 50) / 50

    hi = max(max(b["h"] for b in today), price)
    lo = min(min(b["l"] for b in today), price)
    x[9] = 2 * (price - lo) / (hi - lo) - 1 if hi > lo else 0.0

    mid, half = (y["h"] + y["l"]) / 2, max((y["h"] - y["l"]) / 2, 1e-9)
    x[10] = _clip((price - mid) / half, 2.0) / 2

    span = max(close_t - open_t, 1)
    x[11] = _clip(2 * (t - open_t) / span - 1)

    vols = [b["v"] for b in win[-21:-1]]
    avgv = sum(vols) / len(vols) if vols else 0
    lb = bars[-1]
    direction = 1 if lb["c"] > lb["o"] else (-1 if lb["c"] < lb["o"] else 0)
    x[12] = math.tanh((lb["v"] / avgv - 1) / 2) * direction if avgv > 0 else 0.0
    return x, atr5
