"""Librería de patrones para el modo predictivo.

Calcula, al cierre de cada vela de 5 min y usando SOLO información pasada, ~70 variables:
velas japonesas (envolventes, martillos, estrellas, doji, inside/outside bar, tres soldados...),
velas de 15 y 30 min, estructura de máximos y mínimos, rango de apertura, pivotes y niveles
de ayer, números redondos, dobles techos/suelos, compresión de volatilidad, Bollinger, MACD,
RSI, estocástico, canales de regresión, fuerza de tendencia, VWAP, volumen, gap y calendario.

El mismo código se usa para entrenar (histórico) y en vivo, para que no haya diferencias.
"""
import math
from datetime import datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
CONTEXT = 100  # velas de días anteriores usadas para calentar indicadores
ROUND_STEP = 5  # niveles redondos (5 $ en SPY ≈ 50 puntos del S&P; en el IBEX se usa 100)

NAMES = [
    "vela_cuerpo", "vela_mecha_sup", "vela_mecha_inf", "vela_rango", "vela_cierre_pos",
    "vela1_cuerpo", "vela2_cuerpo", "vela1_cierre_pos", "envolvente", "inside_bar",
    "outside_bar", "martillo_estrella", "doji", "tres_soldados_cuervos", "estrella_manana_tarde",
    "racha", "marubozu", "v15_cuerpo", "v15_cierre_pos", "v15_rango", "v30_cuerpo",
    "v30_cierre_pos", "v30_rango", "ret_1", "ret_3", "ret_6", "ret_12", "ret_24",
    "estructura_max_min", "dist_max_dia", "dist_min_dia", "rango_dia_usado",
    "pos_rango_apertura", "ruptura_rango_apertura", "pivote", "dist_r1", "dist_s1",
    "dist_max_ayer", "dist_min_ayer", "dist_cierre_ayer", "numero_redondo",
    "retestes_max", "retestes_min", "compresion", "bollinger_b", "bollinger_ancho",
    "macd_hist", "macd_pendiente", "rsi", "estocastico", "canal12_pendiente", "canal12_r2",
    "canal24_pendiente", "canal24_r2", "fuerza_tendencia", "dist_ema9", "dist_ema21",
    "dist_ema50", "vwap_bandas", "volumen_rel", "volumen_tendencia", "volumen_direccional",
    "gap", "gap_pendiente", "hora", "dia_semana", "ret_ayer", "cierre_ayer_pos",
    "tendencia_diaria", "precio_vs_media20d", "vol_relativa", "dist_apertura",
]
N = len(NAMES)
LABELS = {
    "vela_cuerpo": "Cuerpo de la vela", "envolvente": "Patrón envolvente", "inside_bar": "Inside bar",
    "outside_bar": "Outside bar", "martillo_estrella": "Martillo / estrella fugaz", "doji": "Doji",
    "tres_soldados_cuervos": "Tres soldados / tres cuervos", "estrella_manana_tarde": "Estrella de la mañana / tarde",
    "racha": "Racha de velas", "marubozu": "Marubozu", "estructura_max_min": "Máximos y mínimos crecientes",
    "ruptura_rango_apertura": "Ruptura del rango de apertura", "pos_rango_apertura": "Posición en rango de apertura",
    "pivote": "Pivote clásico", "numero_redondo": "Número redondo", "retestes_max": "Doble techo",
    "retestes_min": "Doble suelo", "compresion": "Compresión (triángulo)", "bollinger_b": "Bollinger %B",
    "bollinger_ancho": "Ancho de Bollinger", "macd_hist": "MACD", "rsi": "RSI", "estocastico": "Estocástico",
    "canal12_pendiente": "Canal 1 h", "canal24_pendiente": "Canal 2 h", "fuerza_tendencia": "Fuerza de tendencia",
    "vwap_bandas": "Bandas VWAP", "volumen_rel": "Volumen relativo", "gap": "Gap de apertura",
    "hora": "Hora", "dist_max_dia": "Distancia al máximo del día", "dist_min_dia": "Distancia al mínimo del día",
}


def _t(x):
    return math.tanh(x)


def _clip(x, a=1.0):
    return -a if x < -a else (a if x > a else x)


def _linreg(ys):
    n = len(ys)
    if n < 3:
        return 0.0, 0.0
    mx = (n - 1) / 2
    my = sum(ys) / n
    sxx = sum((i - mx) ** 2 for i in range(n))
    sxy = sum((i - mx) * (y - my) for i, y in enumerate(ys))
    slope = sxy / sxx
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (my + slope * (i - mx))) ** 2 for i, y in enumerate(ys))
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return slope, r2


def _daily_stats(daily):
    d = daily[-15:]
    trs = []
    for i in range(1, len(d)):
        pc = d[i - 1]["c"]
        trs.append(max(d[i]["h"] - d[i]["l"], abs(d[i]["h"] - pc), abs(d[i]["l"] - pc)))
    atrd = sum(trs) / len(trs) if trs else daily[-1]["c"] * 0.01
    c20 = [x["c"] for x in daily[-20:]]
    y = daily[-1]
    P = (y["h"] + y["l"] + y["c"]) / 3
    return {"atrd": atrd, "sma20": sum(c20) / len(c20), "sma5": sum(c20[-5:]) / len(c20[-5:]),
            "y": y, "y2": daily[-2], "P": P, "R1": 2 * P - y["l"], "S1": 2 * P - y["h"]}


def day_features(prev, day, daily, open_t, close_t):
    """Variables al cierre de cada vela de hoy.

    prev: velas de días anteriores (se usan las últimas CONTEXT)
    day: velas de hoy (completas), en orden
    daily: velas diarias ANTERIORES a hoy (≥ 3)
    Devuelve lista de (x, atr5) con la misma longitud que `day`.
    """
    prev = prev[-CONTEXT:]
    bars = prev + day
    n0 = len(prev)
    ds = _daily_stats(daily)
    atrd, y = ds["atrd"], ds["y"]
    dow = datetime.fromtimestamp(open_t, ET).weekday()
    span = max(close_t - open_t, 1)

    # estados incrementales sobre todo el contexto
    k9, k21, k50, k12, k26, ks = 2 / 10, 2 / 22, 2 / 51, 2 / 13, 2 / 27, 2 / 10
    e9 = e21 = e50 = e12 = e26 = bars[0]["c"]
    sig = 0.0
    ag = al = None
    gains, losses = [], []
    trs, pdm, ndm = [], [], []
    macd_hist = []
    out = []
    day_hi = day_lo = None
    pv = vv = pv2 = 0.0
    or_hi = or_lo = None
    day_open = day[0]["o"] if day else bars[-1]["c"]

    for i, b in enumerate(bars):
        c = b["c"]
        if i > 0:
            e9 += k9 * (c - e9); e21 += k21 * (c - e21); e50 += k50 * (c - e50)
            e12 += k12 * (c - e12); e26 += k26 * (c - e26)
        macd = e12 - e26
        sig += ks * (macd - sig)
        hist = macd - sig
        # RSI (Wilder) y ATR / DM
        if i > 0:
            pb = bars[i - 1]
            same_day = not (i == n0)  # la primera vela de hoy no hereda el cierre de ayer para el ATR
            d = c - pb["c"]
            if ag is None:
                gains.append(max(d, 0)); losses.append(max(-d, 0))
                if len(gains) == 14:
                    ag, al = sum(gains) / 14, sum(losses) / 14
            else:
                ag = (ag * 13 + max(d, 0)) / 14; al = (al * 13 + max(-d, 0)) / 14
            tr = b["h"] - b["l"]
            if same_day:
                tr = max(tr, abs(b["h"] - pb["c"]), abs(b["l"] - pb["c"]))
            up, dn = b["h"] - pb["h"], pb["l"] - b["l"]
            pdm.append(up if up > dn and up > 0 else 0.0)
            ndm.append(dn if dn > up and dn > 0 else 0.0)
        else:
            tr = b["h"] - b["l"]
            pdm.append(0.0); ndm.append(0.0)
        trs.append(tr)
        macd_hist.append(hist)
        if i < n0:
            continue

        # ----- vela de hoy -----
        j = i - n0
        if day_hi is None:
            day_hi, day_lo = b["h"], b["l"]
        else:
            day_hi, day_lo = max(day_hi, b["h"]), min(day_lo, b["l"])
        tp = (b["h"] + b["l"] + c) / 3
        pv += tp * b["v"]; vv += b["v"]; pv2 += tp * tp * b["v"]
        if j == 5:
            or_hi = max(x["h"] for x in day[:6]); or_lo = min(x["l"] for x in day[:6])

        atr = max(sum(trs[-14:]) / len(trs[-14:]), c * 0.0003)
        x = [0.0] * N
        b1 = bars[i - 1]; b2 = bars[i - 2]; b3 = bars[i - 3]
        rng = b["h"] - b["l"]
        body = c - b["o"]
        x[0] = _t(body / atr)
        x[1] = _t((b["h"] - max(b["o"], c)) / atr)
        x[2] = _t((min(b["o"], c) - b["l"]) / atr)
        x[3] = _t(rng / atr - 1)
        x[4] = 2 * (c - b["l"]) / rng - 1 if rng > 0 else 0.0
        x[5] = _t((b1["c"] - b1["o"]) / atr)
        x[6] = _t((b2["c"] - b2["o"]) / atr)
        r1 = b1["h"] - b1["l"]
        x[7] = 2 * (b1["c"] - b1["l"]) / r1 - 1 if r1 > 0 else 0.0
        body1 = b1["c"] - b1["o"]
        if body > 0 > body1 and c >= b1["o"] and b["o"] <= b1["c"]:
            x[8] = 1.0
        elif body < 0 < body1 and c <= b1["o"] and b["o"] >= b1["c"]:
            x[8] = -1.0
        x[9] = 1.0 if b["h"] < b1["h"] and b["l"] > b1["l"] else 0.0
        if b["h"] > b1["h"] and b["l"] < b1["l"]:
            x[10] = 1.0 if body > 0 else -1.0
        ab = abs(body)
        uw, lw = b["h"] - max(b["o"], c), min(b["o"], c) - b["l"]
        if rng > 0.5 * atr:
            if lw >= 2 * ab and uw <= 0.5 * max(ab, 1e-9) + 0.1 * rng:
                x[11] = 1.0
            elif uw >= 2 * ab and lw <= 0.5 * max(ab, 1e-9) + 0.1 * rng:
                x[11] = -1.0
        x[12] = 1.0 if rng > 0 and ab <= 0.1 * rng else 0.0
        if c > b1["c"] > b2["c"] > b3["c"] and body > 0 and body1 > 0 and b2["c"] > b2["o"]:
            x[13] = 1.0
        elif c < b1["c"] < b2["c"] < b3["c"] and body < 0 and body1 < 0 and b2["c"] < b2["o"]:
            x[13] = -1.0
        body2 = b2["c"] - b2["o"]
        if body2 < -0.6 * atr and abs(body1) < 0.3 * atr and body > 0.6 * atr and c > b2["o"] + body2 / 2:
            x[14] = 1.0
        elif body2 > 0.6 * atr and abs(body1) < 0.3 * atr and body < -0.6 * atr and c < b2["o"] + body2 / 2:
            x[14] = -1.0
        streak, k = 0, i
        while k > 0 and streak < 6:
            dd = bars[k]["c"] - bars[k - 1]["c"]
            if dd == 0 or (streak and (dd > 0) != (streak > 0)):
                break
            streak += 1 if dd > 0 else -1
            k -= 1
        x[15] = streak / 6
        if rng > atr and ab / rng > 0.9:
            x[16] = 1.0 if body > 0 else -1.0
        for (off, size) in ((17, 3), (20, 6)):
            grp = bars[i - size + 1:i + 1]
            go, gc = grp[0]["o"], c
            gh, gl = max(z["h"] for z in grp), min(z["l"] for z in grp)
            x[off] = _t((gc - go) / (atr * math.sqrt(size)))
            x[off + 1] = 2 * (gc - gl) / (gh - gl) - 1 if gh > gl else 0.0
            x[off + 2] = _t((gh - gl) / (atr * math.sqrt(size)) - 1)
        for kk, lag in enumerate((1, 3, 6, 12, 24)):
            x[23 + kk] = _t((c - bars[i - lag]["c"]) / (atr * math.sqrt(lag)))
        seg = bars[i - 11:i + 1]
        blocks = [seg[0:4], seg[4:8], seg[8:12]]
        hs = [max(z["h"] for z in bl) for bl in blocks]
        ls = [min(z["l"] for z in bl) for bl in blocks]
        sc = 0
        for a_, b_ in ((0, 1), (1, 2)):
            sc += (1 if hs[b_] > hs[a_] else -1) + (1 if ls[b_] > ls[a_] else -1)
        x[28] = sc / 4
        x[29] = _t((day_hi - c) / atr / 3)
        x[30] = _t((c - day_lo) / atr / 3)
        x[31] = _t((day_hi - day_lo) / atrd - 1)
        if or_hi is not None and j > 5:
            half = max((or_hi - or_lo) / 2, 1e-9)
            x[32] = _clip((c - (or_hi + or_lo) / 2) / half, 3) / 3
            x[33] = 1.0 if c > or_hi else (-1.0 if c < or_lo else 0.0)
        x[34] = _t((c - ds["P"]) / atrd * 2)
        x[35] = _t((c - ds["R1"]) / atr / 3)
        x[36] = _t((c - ds["S1"]) / atr / 3)
        x[37] = _t((c - y["h"]) / atr / 3)
        x[38] = _t((c - y["l"]) / atr / 3)
        x[39] = _t((c - y["c"]) / atr / 3)
        rn = round(c / ROUND_STEP) * ROUND_STEP
        x[40] = _t((c - rn) / atr)
        today = bars[n0:i + 1]
        x[41] = min(sum(1 for z in today[:-1] if day_hi - z["h"] <= 0.25 * atr and z["h"] < day_hi), 3) / 3
        x[42] = min(sum(1 for z in today[:-1] if z["l"] - day_lo <= 0.25 * atr and z["l"] > day_lo), 3) / 3
        a6 = sum(trs[-6:]) / 6
        a24 = sum(trs[-24:]) / len(trs[-24:])
        x[43] = _t(math.log(max(a6, 1e-9) / max(a24, 1e-9)))
        cl20 = [z["c"] for z in bars[i - 19:i + 1]]
        m20 = sum(cl20) / 20
        sd20 = math.sqrt(sum((v - m20) ** 2 for v in cl20) / 20)
        x[44] = _clip((c - m20) / (2 * sd20), 1.5) / 1.5 if sd20 > 0 else 0.0
        x[45] = _t(math.log(max(4 * sd20, 1e-9) / (atr * 4)))
        x[46] = _t(hist / atr * 4)
        x[47] = _t((hist - macd_hist[-2]) / atr * 8)
        if ag is not None:
            rsi = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
            x[48] = (rsi - 50) / 50
        h14 = max(z["h"] for z in bars[i - 13:i + 1]); l14 = min(z["l"] for z in bars[i - 13:i + 1])
        x[49] = 2 * (c - l14) / (h14 - l14) - 1 if h14 > l14 else 0.0
        for kk, w in ((50, 12), (52, 24)):
            slope, r2 = _linreg([z["c"] for z in bars[i - w + 1:i + 1]])
            x[kk] = _t(slope * w / atr / 2)
            x[kk + 1] = r2 * (1 if slope > 0 else -1)
        sp, sn, st = sum(pdm[-14:]), sum(ndm[-14:]), sum(trs[-14:])
        x[54] = (sp - sn) / st if st > 0 else 0.0
        x[55] = _t((c - e9) / atr)
        x[56] = _t((c - e21) / atr / 2)
        x[57] = _t((c - e50) / atr / 3)
        vwap = pv / vv if vv > 0 else c
        vsd = math.sqrt(max(pv2 / vv - vwap * vwap, 0)) if vv > 0 else 0
        x[58] = _clip((c - vwap) / vsd, 3) / 3 if vsd > 0 else 0.0
        v20 = [z["v"] for z in bars[i - 20:i]]
        av20 = sum(v20) / len(v20) if v20 else 0
        x[59] = _t(math.log((b["v"] + 1) / (av20 + 1)))
        av3 = sum(z["v"] for z in bars[i - 2:i + 1]) / 3
        x[60] = _t(math.log((av3 + 1) / (av20 + 1)))
        seg12 = bars[i - 11:i + 1]
        upv = sum(z["v"] for z in seg12 if z["c"] > z["o"]); dnv = sum(z["v"] for z in seg12 if z["c"] < z["o"])
        x[61] = (upv - dnv) / (upv + dnv) if upv + dnv > 0 else 0.0
        gap = day_open - y["c"]
        x[62] = _t(2 * gap / atrd)
        x[63] = _clip((c - y["c"]) / gap, 2) / 2 if abs(gap) > 0.05 * atrd else 0.0
        x[64] = 2 * ((b["t"] + 300 - open_t) / span) - 1
        x[65] = (dow - 2) / 2
        x[66] = _t((y["c"] - ds["y2"]["c"]) / atrd)
        x[67] = 2 * (y["c"] - y["l"]) / (y["h"] - y["l"]) - 1 if y["h"] > y["l"] else 0.0
        x[68] = _t((ds["sma5"] - ds["sma20"]) / atrd)
        x[69] = _t((c - ds["sma20"]) / (2 * atrd))
        x[70] = _t(math.log(atr * math.sqrt(78) / atrd))
        x[71] = _t(2 * (c - day_open) / atrd)
        out.append((x, atr))
    return out
