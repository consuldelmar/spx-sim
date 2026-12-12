"""Núcleo del agente: modelo que aprende, gestor de operaciones y ciclo del día.

El mismo código se usa en vivo, en el calentamiento histórico y en la búsqueda
nocturna de parámetros, para que lo que se prueba sea exactamente lo que opera.
"""
import math

from . import config as C
from . import features as F
from . import variants as V


# ----------------------------- Modelo -----------------------------
class Model:
    """Regresión logística online: probabilidad de que SPY suba en los próximos 30 min."""

    def __init__(self, d=None):
        d = d or {}
        self.w = list(d.get("w") or prior_weights())
        self.b = float(d.get("b", 0.0))
        self.n = int(d.get("n", 0))

    def z(self, x):
        return self.b + sum(wi * xi for wi, xi in zip(self.w, x))

    def _fit(self, x):
        if len(self.w) < len(x):  # versiones con más señales (p. ej. "velas")
            self.w += [0.0] * (len(x) - len(self.w))

    def p(self, x):
        self._fit(x)
        z = max(-30.0, min(30.0, self.z(x)))
        return 1.0 / (1.0 + math.exp(-z))

    def update(self, x, y, lr, l2=C.L2, weight=1.0):
        self._fit(x)
        g = (self.p(x) - y) * weight
        for i, xi in enumerate(x):
            self.w[i] -= lr * (g * xi + l2 * self.w[i])
        self.b -= lr * g
        self.n += 1

    def why(self, x, k=3):
        c = sorted(((F.NAMES[i], self.w[i] * x[i]) for i in range(F.N)), key=lambda a: -abs(a[1]))
        return [[n, round(v, 3)] for n, v in c[:k]]

    def to_dict(self):
        return {"w": [round(v, 6) for v in self.w], "b": round(self.b, 6), "n": self.n}


def prior_weights():
    """Punto de partida suave (seguir el impulso del día). El aprendizaje lo corrige."""
    w = [0.0] * F.N
    w[F.NAMES.index("mov_dia")] = 0.15
    w[F.NAMES.index("vs_vwap")] = 0.15
    w[F.NAMES.index("ema_9_21")] = 0.15
    return w


# ----------------------------- Gestor de operaciones -----------------------------
def new_trader(usd, date, fx):
    return {"cash": usd, "start": usd, "pos": None, "trades": [], "cool_until": 0,
            "date": date, "fx": fx}


def _fill(px, side, entering):
    adverse = side if entering else -side
    return px + adverse * C.HALF_SPREAD_SPY


def required_edge(P, atr):
    """Ventaja mínima: umbral aprendido + lo que se come el spread frente al movimiento típico."""
    cost_atr = 2 * C.HALF_SPREAD_SPY / max(atr, 1e-9)
    return P["thr"] + C.COST_EDGE_W * cost_atr / (2 * C.BARRIER_K)


def _open(tr, side, price, t, atr, P, p_up, why, strategy="intradia"):
    fill = _fill(price, side, True)
    qty = tr["cash"] * C.LEVERAGE / fill
    liq = fill * (1 - side * C.MARGIN_STOP / C.LEVERAGE)   # nunca perder más del 50 % del capital
    if strategy == "intradia":
        stop = fill - side * P["sl_atr"] * atr
        stop = max(stop, liq) if side > 0 else min(stop, liq)
        tp = fill + side * P["tp_atr"] * atr
    else:  # reversión de cierre: se mantiene hasta el cierre (solo el stop de margen)
        stop, tp = liq, fill * (1 + side * 0.5)
    tr["pos"] = {
        "side": side, "qty": qty, "entry": fill, "entry_t": t, "atr": atr, "strategy": strategy,
        "stop": stop, "tp": tp, "lev": C.LEVERAGE,
        "best": fill, "trailed": False, "p_up": round(p_up, 4), "why": why,
        "eq0": tr["cash"],
    }


def _close(tr, price, t, reason, P):
    pos = tr["pos"]
    fill = _fill(price, pos["side"], False)
    pnl = pos["side"] * pos["qty"] * (fill - pos["entry"])
    tr["cash"] += pnl
    tr["trades"].append({
        "date": tr["date"], "side": "long" if pos["side"] > 0 else "short",
        "entry_t": pos["entry_t"], "entry": round(pos["entry"], 4),
        "exit_t": t, "exit": round(fill, 4), "qty": round(pos["qty"], 6),
        "pnl_eur": round(pnl / tr["fx"], 4), "ret_pct": round(100 * pnl / pos["eq0"], 4),
        "reason": reason, "p_up": pos["p_up"], "why": pos["why"],
        "strategy": pos.get("strategy", "intradia"),
        "sl": round(pos["stop"], 4), "tp": round(pos["tp"], 4),
    })
    tr["pos"] = None
    tr["cool_until"] = t + int(P["cooldown"]) * C.BAR_SEC


def _stop_reason(pos):
    return "stop_dinamico" if pos["trailed"] else "stop_loss"


def check_bar(tr, bar, P):
    """Revisa si dentro de la vela se tocó el stop o el take profit (simulación intravela)."""
    pos = tr["pos"]
    if not pos or bar["t"] < pos["entry_t"]:
        return
    s, end = pos["side"], bar["t"] + C.BAR_SEC
    o, h, l = bar["o"], bar["h"], bar["l"]
    adverse, favour = (l, h) if s > 0 else (h, l)
    # 1) hueco al abrir la vela
    if (o - pos["stop"]) * s <= 0:
        return _close(tr, o, end, _stop_reason(pos), P)
    if (o - pos["tp"]) * s >= 0:
        return _close(tr, o, end, "take_profit", P)
    # 2) dentro de la vela (si se tocan ambos, se asume lo peor: el stop)
    if (adverse - pos["stop"]) * s <= 0:
        return _close(tr, pos["stop"], end, _stop_reason(pos), P)
    if (favour - pos["tp"]) * s >= 0:
        return _close(tr, pos["tp"], end, "take_profit", P)
    # 3) stop dinámico (solo estrategia intradía)
    if P["trail_atr"] > 0 and pos.get("strategy", "intradia") == "intradia":
        pos["best"] = max(pos["best"], favour) if s > 0 else min(pos["best"], favour)
        ns = pos["best"] - s * P["trail_atr"] * pos["atr"]
        if (ns - pos["stop"]) * s > 0:
            pos["stop"] = ns
            if (ns - pos["entry"]) * s > 0:
                pos["trailed"] = True


def _handover(tr, price, t, p_up, why):
    """Relevo a las 15:40: la intradía debe cerrar y la reversión de cierre abriría en el MISMO sentido.

    En lugar de cerrar y volver a abrir (pagando el spread dos veces), se mantiene la posición:
    la intradía se apunta cerrada al precio sin spread de salida y la de cierre empieza a ese precio,
    sin spread de entrada y con las mismas acciones. El coste total es un solo spread, como en la realidad.
    """
    pos = tr["pos"]
    s = pos["side"]
    pnl = s * pos["qty"] * (price - pos["entry"])
    tr["cash"] += pnl
    tr["trades"].append({
        "date": tr["date"], "side": "long" if s > 0 else "short",
        "entry_t": pos["entry_t"], "entry": round(pos["entry"], 4),
        "exit_t": t, "exit": round(price, 4), "qty": round(pos["qty"], 6),
        "pnl_eur": round(pnl / tr["fx"], 4), "ret_pct": round(100 * pnl / pos["eq0"], 4),
        "reason": "relevo_cierre", "p_up": pos["p_up"], "why": pos["why"], "strategy": "intradia",
        "sl": round(pos["stop"], 4), "tp": round(pos["tp"], 4),
    })
    liq = price * (1 - s * C.MARGIN_STOP / C.LEVERAGE)
    tr["pos"] = {
        "side": s, "qty": pos["qty"], "entry": price, "entry_t": t, "atr": pos["atr"], "strategy": "cierre",
        "stop": liq, "tp": price * (1 + s * 0.5), "lev": C.LEVERAGE, "best": price, "trailed": False,
        "p_up": round(p_up, 4), "why": why, "eq0": tr["cash"], "relevo": True,
    }


def check_price(tr, price, t, P):
    pos = tr["pos"]
    if not pos:
        return
    s = pos["side"]
    if (price - pos["stop"]) * s <= 0:
        _close(tr, price, t, _stop_reason(pos), P)
    elif (price - pos["tp"]) * s >= 0:
        _close(tr, price, t, "take_profit", P)


def decide(tr, price, t, p_up, atr, P, can_enter, must_flat, why):
    check_price(tr, price, t, P)
    edge = p_up - 0.5
    pos = tr["pos"]
    if pos and pos.get("strategy") == "cierre":
        return
    if pos:
        if must_flat:
            return _close(tr, price, t, "cierre_dia", P)
        if pos["side"] * edge < -P["exit_thr"]:
            _close(tr, price, t, "señal_contraria", P)
    if tr["pos"] is None and can_enter and t >= tr["cool_until"] and abs(edge) >= required_edge(P, atr):
        _open(tr, 1 if edge > 0 else -1, price, t, atr, P, p_up, why)


def time_flags(t, open_t, close_t):
    since, left = (t - open_t) / 60, (close_t - t) / 60
    return since >= C.NO_ENTRY_FIRST_MIN and left > C.NO_ENTRY_LAST_MIN, left <= C.FLATTEN_LAST_MIN


def equity(tr, price):
    pos = tr["pos"]
    if not pos:
        return tr["cash"]
    return tr["cash"] + pos["side"] * pos["qty"] * (_fill(price, pos["side"], False) - pos["entry"])


# ----------------------------- Ciclo del día -----------------------------
def eod_active(state):
    """¿Usar hoy la reversión de cierre? Sí si sus últimos días (seguidos en la sombra) suman positivo."""
    if V.get(state).get("eod_siempre"):
        return True
    h = state.get("eod_hist", [])
    if len(h) < C.EOD_MIN_DAYS:
        return True
    return sum(r for _, r in h[-C.EOD_WINDOW:]) > 0


def new_state():
    return {"version": 1, "model": Model().to_dict(), "params": dict(C.DEFAULT_PARAMS),
            "params_history": [], "samples": [], "daily": [], "day": None,
            "warmed": False, "pred_total": {"n": 0, "ok": 0, "nc": 0, "okc": 0}}


class Engine:
    def __init__(self, state, learn_online=True):
        self.s = state
        self.model = Model(state.get("model"))
        self.learn = learn_online
        self.v = V.get(state)

    @property
    def P(self):
        return self.s["params"]

    @property
    def day(self):
        return self.s["day"]

    def start_day(self, date, fx, open_t, close_t):
        # capital compuesto: cada día empieza con lo que acabó el anterior (el primero, con 1.000 €)
        cap = self.s.get("capital", C.DAILY_BUDGET_EUR)
        usd = cap * fx
        self.s["day"] = {
            "date": date, "fx": fx, "open_t": open_t, "close_t": close_t,
            "trader": new_trader(usd, date, fx), "last_bar_t": 0, "pending": [],
            "ticks": [], "bars": [], "pred": {"n": 0, "ok": 0, "nc": 0, "okc": 0}, "pbars": [],
            "settled": False, "last": None, "start_eur": cap,
        }

    def _features(self, ctx, day_start, price, t):
        d = self.day
        x, atr = F.compute(self.s["daily"], ctx, day_start, price, t, d["open_t"], d["close_t"])
        if x is not None and self.v.get("features") == "velas":
            x = list(x) + V.candles(ctx, day_start, atr)
        return x, atr

    def signal(self, x, ctx, day_start, price, atr):
        """(probabilidad que usa el gestor, probabilidad del modelo)."""
        pm = self.model.p(x)
        return V.signal(self.v["signal"], pm, ctx, day_start, price, atr, self.s), pm

    def _record(self, smp, y):
        d = self.day
        ok = int((smp["p"] > 0.5) == bool(y))
        conf = abs(smp["p"] - 0.5) >= self.P["thr"]
        for st in (d["pred"], self.s["pred_total"]):
            st["n"] += 1; st["ok"] += ok
            if conf:
                st["nc"] += 1; st["okc"] += ok
        if "pm" in smp:  # aciertos del modelo (para la versión "solo en buena racha")
            self.s["acc_hist"] = (self.s.get("acc_hist", []) + [int((smp["pm"] > 0.5) == bool(y))])[-V.ACC_WINDOW:]
        if self.learn:
            self.model.update(smp["x"], y, C.ONLINE_LR)
        d.setdefault("new_samples", []).append([[round(v, 4) for v in smp["x"]], y, d["date"]])

    def _label(self, t, px, bar=None, final=False):
        """Comprueba las predicciones pendientes y aprende de ellas."""
        d, keep = self.day, []
        for smp in d["pending"]:
            age = t - smp["t"]
            y = None
            if C.LABEL_MODE == "barrier" and "up" in smp:
                if bar is not None and bar["t"] >= smp["t"]:
                    hu, hd = bar["h"] >= smp["up"], bar["l"] <= smp["dn"]
                    if hu and hd:
                        continue  # ambiguo: se descarta
                    if hu or hd:
                        self._record(smp, 1 if hu else 0)
                        continue
                if age >= C.BARRIER_H * C.BAR_SEC or (final and age >= 3 * C.BAR_SEC):
                    ret = px / smp["px"] - 1
                    if abs(ret) >= C.MIN_MOVE:
                        y = 1 if ret > 0 else 0
                elif not final:
                    keep.append(smp)
                    continue
            elif age >= C.HORIZON_BARS * C.BAR_SEC or (final and age >= 3 * C.BAR_SEC):
                ret = px / smp["px"] - 1
                if abs(ret) >= C.MIN_MOVE:
                    y = 1 if ret > 0 else 0
            elif not final:
                keep.append(smp)
                continue
            if y is not None:
                self._record(smp, y)
        d["pending"] = keep

    def on_bar(self, bar, ctx, day_start):
        """Procesa una vela de 5 min cerrada. ctx = velas hasta esta (incluida)."""
        d = self.day
        check_bar(d["trader"], bar, self.P)
        d["last_bar_t"] = bar["t"]
        d["bars"].append([bar["t"], round(bar["o"], 3), round(bar["h"], 3),
                          round(bar["l"], 3), round(bar["c"], 3)])
        t_end = bar["t"] + C.BAR_SEC
        self._label(t_end, bar["c"], bar=bar)
        x, atr = self._features(ctx, day_start, bar["c"], t_end)
        if x is not None:
            p, pm = self.signal(x, ctx, day_start, bar["c"], atr)
            smp = {"t": t_end, "x": x, "px": bar["c"], "p": p, "pm": pm}
            if C.LABEL_MODE == "barrier":
                smp["up"] = bar["c"] + C.BARRIER_K * atr
                smp["dn"] = bar["c"] - C.BARRIER_K * atr
            d["pending"].append(smp)
            # predicción "honesta" (hecha antes de conocer el futuro) para la búsqueda nocturna
            d.setdefault("pbars", []).append([bar["t"], round(bar["o"], 3), round(bar["h"], 3),
                                              round(bar["l"], 3), round(bar["c"], 3),
                                              round(smp["p"], 5), round(atr, 5)])
        return x, atr

    def decide(self, price, t, ctx, day_start, x=None, atr=None):
        d = self.day
        if x is None:
            x, atr = self._features(ctx, day_start, price, t)
        if x is None:
            return None
        p, _ = self.signal(x, ctx, day_start, price, atr)
        can_enter, must_flat = time_flags(t, d["open_t"], d["close_t"])
        can_enter = can_enter and self.v.get("intradia", True)
        why = self.model.why(x)
        if must_flat:
            self._maybe_handover(price, t, p)
        decide(d["trader"], price, t, p, atr, self.P, can_enter, must_flat, why)
        self._end_of_day_reversal(price, t, p, atr)
        d["ticks"].append([t, round(price, 3), round(p, 4)])
        d["last"] = {"t": t, "price": price, "p_up": round(p, 4), "why": why,
                     "atr": round(atr, 4), "x": [round(v, 3) for v in x]}
        return p

    def _maybe_handover(self, price, t, p):
        """Si la intradía sigue abierta y la reversión de cierre va a entrar en el mismo sentido, se pasa
        la posición de una a otra sin cerrarla (ver _handover). Mismas condiciones que _end_of_day_reversal."""
        d = self.day
        tr = d["trader"]
        check_price(tr, price, t, self.P)   # si justo ahora toca su stop u objetivo, se cierra por eso
        pos = tr["pos"]
        left = (d["close_t"] - t) / 60
        if (not pos or pos.get("strategy", "intradia") != "intradia" or not C.EOD_ENABLED or d.get("eod")
                or not d["bars"] or not (C.EOD_LAST_MIN < left <= C.EOD_START_MIN)):
            return
        day_open = d["bars"][0][1]
        side = -1 if price > day_open else (1 if price < day_open else 0)
        if side and side == pos["side"] and eod_active(self.s):
            _handover(tr, price, t, p, [["reversion_cierre", round(-side * abs(price / day_open - 1) * 100, 3)]])

    def _end_of_day_reversal(self, price, t, p, atr):
        """Estrategia 2: en los últimos 20 min, apuesta contra el movimiento del día hasta el cierre.

        Validada en 15 meses de datos (gana tanto en desarrollo como en prueba). El agente la
        sigue en la sombra todos los días y solo la usa si sus últimos 40 días suman positivo.
        """
        d = self.day
        left = (d["close_t"] - t) / 60
        if not C.EOD_ENABLED or d.get("eod") or not d["bars"] or not (C.EOD_LAST_MIN < left <= C.EOD_START_MIN):
            return
        day_open = d["bars"][0][1]
        side = -1 if price > day_open else (1 if price < day_open else 0)
        active = eod_active(self.s)
        d["eod"] = {"side": side, "px": price, "t": t, "active": active,
                    "day_move_pct": round(100 * (price / day_open - 1), 3)}
        tr = d["trader"]
        if side and active and tr["pos"] is None:
            _open(tr, side, price, t, atr, self.P, p,
                  [["reversion_cierre", round(-side * abs(price / day_open - 1) * 100, 3)]], strategy="cierre")

    def end_day(self, price, t):
        d = self.day
        tr = d["trader"]
        eod = d.get("eod")
        if eod and eod["side"]:
            s, h = eod["side"], C.HALF_SPREAD_SPY
            r = s * ((price - s * h) - (eod["px"] + s * h)) / eod["px"] * C.LEVERAGE * 100
            eod["shadow_ret_pct"] = round(r, 4)
            self.s["eod_hist"] = (self.s.get("eod_hist", []) + [[d["date"], round(r, 4)]])[-250:]
        if d.get("pbars"):
            self.s["phist"] = (self.s.get("phist", []) + [{
                "date": d["date"], "open_t": d["open_t"], "close_t": d["close_t"],
                "items": d["pbars"]}])[-(C.SEARCH_DAYS + 3):]
            self.s["_phist_dirty"] = True
        if tr["pos"]:
            _close(tr, price, t, "cierre_dia", self.P)
        self._label(t, price, final=True)
        d["pending"] = []
        d["settled"] = True
        self.s["samples"].extend(d.pop("new_samples", []))
        self.s["samples"] = self.s["samples"][-C.SAMPLES_MAX:]
        self.s["_samples_dirty"] = True
        self.s["model"] = self.model.to_dict()
        trades = tr["trades"]
        wins = sum(1 for x in trades if x["pnl_eur"] > 0)
        start_eur = d.get("start_eur", C.DAILY_BUDGET_EUR)
        end_eur = tr["cash"] / d["fx"]
        self.s["capital"] = end_eur
        bh = (d["bars"][-1][4] / d["bars"][0][1] - 1) if d["bars"] else 0.0
        pr = d["pred"]
        by_s = {}
        for x in trades:
            by_s[x.get("strategy", "intradia")] = by_s.get(x.get("strategy", "intradia"), 0) + x["pnl_eur"]
        return {
            "date": d["date"], "fx": round(d["fx"], 5),
            "pnl_intradia": round(by_s.get("intradia", 0.0), 4), "pnl_cierre": round(by_s.get("cierre", 0.0), 4),
            "eod": eod,
            "start_eur": round(start_eur, 4),
            "end_eur": round(end_eur, 4), "pnl_eur": round(end_eur - start_eur, 4),
            "ret_pct": round(100 * (end_eur / start_eur - 1), 4),
            "n_trades": len(trades), "wins": wins,
            "longs": sum(1 for x in trades if x["side"] == "long"),
            "bh_pct": round(100 * bh * C.LEVERAGE, 4),
            "bh_eur": round(start_eur * bh * C.LEVERAGE, 4), "leverage": C.LEVERAGE,
            "pred_n": pr["n"], "pred_ok": pr["ok"], "pred_nc": pr["nc"], "pred_okc": pr["okc"],
            "params": dict(self.P),
        }, trades

    def save_model(self):
        self.s["model"] = self.model.to_dict()
