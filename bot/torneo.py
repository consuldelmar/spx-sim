"""Torneo del modo conservador: varias versiones operan en la sombra con las mismas velas.

Cada noche, después de liquidar el día en vivo:
1. Cada versión (bot/variants.py) repite el día vela a vela, sin mirar el futuro, con su propio
   modelo y sus propios parámetros, y luego aprende igual que la versión en vivo (reentreno +
   prueba y error de stops, take profit y umbral con sus últimos 15 días).
2. Se puntúan con su rentabilidad compuesta de los últimos 40 y 120 días.
3. Si otra versión supera a la titular por más de 1 punto en las dos ventanas, gana en ambas y
   han pasado al menos 20 días desde el último cambio, pasa a operar en vivo (hereda su modelo y
   sus parámetros; el capital en vivo no cambia).

Los estados de las versiones (con miles de ejemplos cada uno) viven en la rama "torneo-estado",
que se sobrescribe cada noche, para no engordar el historial de main. En la web solo se publica el
resumen (docs/data/torneo.json).

Uso: python -m bot.torneo iniciar   # calentamiento de todas las versiones (~1 año de historia)
"""
import gzip
import json
import os
import sys
import time
from datetime import timedelta

from . import config as C
from . import variants as V
from .data import Alpaca, aggregate_daily, default_close, et_date, fx_for, fx_series
from .engine import new_state
from .learn import nightly as learn_nightly
from .storage import DATA_DIR, ROOT, load_state, read_json, save_state, write_json

DIR = os.environ.get("SPX_TORNEO_DIR") or os.path.join(ROOT, "torneo_estado")
W_SHORT, W_LONG = 40, 120
MARGIN = 1.0           # puntos porcentuales de ventaja exigidos en cada ventana
MIN_LONG = 60          # días mínimos de historia para la ventana larga
MIN_DAYS_BETWEEN = 20  # días mínimos entre cambios de titular
KEEP_DAYS = 400


def log(*a):
    print(time.strftime("%H:%M:%S"), "[torneo]", *a, flush=True)


# ----------------------------------------------------------------- estado
def _path(name):
    return os.path.join(DIR, f"{name}.json.gz")


def load_variant(name):
    try:
        with gzip.open(_path(name), "rt") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save_variant(name, st):
    os.makedirs(DIR, exist_ok=True)
    st = {k: v for k, v in st.items() if not k.startswith("_")}
    with gzip.open(_path(name), "wt") as f:
        json.dump(st, f, separators=(",", ":"))


def load_meta():
    return read_json(os.path.join(DIR, "meta.json"), {}) or {}


def save_meta(meta):
    os.makedirs(DIR, exist_ok=True)
    write_json(os.path.join(DIR, "meta.json"), meta, compact=False)
    open(os.path.join(DIR, ".cambiado"), "w").write(str(time.time()))


# ----------------------------------------------------------------- puntuación
def comp(rets):
    c = 1.0
    for r in rets:
        c *= 1 + r / 100
    return 100 * (c - 1)


def score(hist, n):
    rets = [h[1] for h in hist[-n:]]
    return comp(rets) if rets else None


def pick_champion(hists, titular, days_since_change):
    """Devuelve la versión que debe pasar a operar, o None si la titular sigue."""
    if days_since_change < MIN_DAYS_BETWEEN or titular not in hists:
        return None
    t = hists[titular]
    if len(t) < MIN_LONG:
        return None
    ts, tl = score(t, W_SHORT), score(t, W_LONG)
    best, best_val = None, None
    for name, h in hists.items():
        if name == titular or len(h) < MIN_LONG:
            continue
        s, l = score(h, W_SHORT), score(h, W_LONG)
        if s > 0 and l > 0 and s >= ts + MARGIN and l >= tl + MARGIN:
            if best is None or s + l > best_val:
                best, best_val = name, s + l
    return best


def adopt(live, st, name):
    """La versión en vivo pasa a ser `name`: hereda su aprendizaje, conserva su capital y su día."""
    for k in ("model", "params", "samples", "phist", "eod_hist", "acc_hist"):
        if k in st:
            live[k] = json.loads(json.dumps(st[k]))
    live["variant"] = name
    live["_samples_dirty"] = True
    live["_phist_dirty"] = True


# ----------------------------------------------------------------- publicación
def publish(meta, hists, now):
    out = {"updated": now, "titular": meta.get("titular", "actual"), "inicio": meta.get("inicio"),
           "cambios": meta.get("cambios", []),
           "reglas": {"ventana_corta": W_SHORT, "ventana_larga": W_LONG, "margen_puntos": MARGIN,
                      "dias_entre_cambios": MIN_DAYS_BETWEEN},
           "variantes": []}
    for name, cfg in V.VARIANTS.items():
        h = hists.get(name) or []
        n = sum(x[2] for x in h); w = sum(x[3] for x in h)
        out["variantes"].append({
            "id": name, "nombre": cfg["nombre"], "dias": [[x[0], round(x[1], 4)] for x in h[-260:]],
            "n_dias": len(h), "r40": None if len(h) < 5 else round(score(h, W_SHORT), 2),
            "r120": None if len(h) < 5 else round(score(h, W_LONG), 2), "total": round(comp([x[1] for x in h]), 2),
            "ops": n, "acierto": round(100 * w / n, 1) if n else None,
            "en_vivo_desde": meta.get("inicio_vivo")})
    write_json(os.path.join(DATA_DIR, "torneo.json"), out)


# ----------------------------------------------------------------- calentamiento
def iniciar(client=None, now=None):
    from .run import replay_day, _dt
    client = client or Alpaca()
    now = now or client.clock()["now"]
    today = et_date(now)
    start = _dt(now) - timedelta(days=int((C.WARMUP_TRADING_DAYS + C.WARMUP_CONTEXT_DAYS) * 1.5) + 10)
    log("Descargando historia…")
    from datetime import datetime
    from .data import ET
    t_et = datetime.fromtimestamp(now, ET)
    incl_today = t_et.hour * 60 + t_et.minute >= 16 * 60 + 5   # tras el cierre, el día de hoy ya cuenta
    bars = [b for b in client.bars(start, _dt(now)) if et_date(b["t"]) < today or (incl_today and et_date(b["t"]) == today)]
    daily_all = aggregate_daily(bars)
    try:
        close_map = client.calendar(daily_all[0]["date"], today)
    except Exception:  # noqa: BLE001
        close_map = {}
    by_day = {}
    for b in bars:
        by_day.setdefault(et_date(b["t"]), []).append(b)
    for d, bl in by_day.items():
        close_map.setdefault(d, default_close(bl))
    dates = [x["date"] for x in daily_all]
    replay = dates[C.WARMUP_CONTEXT_DAYS:][-C.WARMUP_TRADING_DAYS:]
    fxs = fx_series(replay[0], today) if replay else {}
    hists = {}
    for name in V.VARIANTS:
        t0 = time.time()
        st = new_state()
        st["variant"] = name
        hist = []
        for k, d in enumerate(replay):
            st["daily"] = [x for x in daily_all if x["date"] < d][-80:]
            st["day"] = None
            summ, _ = replay_day(st, bars, d, fx_for(fxs, d), close_map[d])
            if k >= 4:
                learn_nightly(st, d, tag="torneo")
            hist.append([d, summ["ret_pct"], summ["n_trades"], summ["wins"]])
        st["day"] = None
        st["daily"] = daily_all[-80:]
        st["warmed"] = True
        st["torneo_dias"] = hist
        save_variant(name, st)
        hists[name] = hist
        log(f"{name}: {len(hist)} días, {comp([h[1] for h in hist]):+.1f} % en total, "
            f"últimos 40 días {score(hist, W_SHORT):+.1f} % ({time.time() - t0:.0f} s)")
    meta = {"inicio": replay[0] if replay else None, "inicio_vivo": today, "titular": "actual",
            "cambios": [], "ultimo": replay[-1] if replay else None, "dias": 0}
    save_meta(meta)
    publish(meta, hists, now)
    return meta


# ----------------------------------------------------------------- cada noche
def nightly(live, client, now):
    """Repite el día liquidado con cada versión, aprende, puntúa y, si toca, cambia la titular."""
    from .run import replay_day, _dt
    meta = load_meta()
    day = live.get("day")
    if not meta or not day or not day.get("settled"):
        if not meta:
            log("Sin iniciar (python -m bot.torneo iniciar).")
        return None
    d = day["date"]
    if meta.get("ultimo") and meta["ultimo"] >= d:
        return None
    bars = client.bars(_dt(day["open_t"]) - timedelta(days=5), _dt(day["close_t"] + 3600))
    if not any(et_date(b["t"]) == d for b in bars):
        log("Sin velas del día.")
        return None
    hists = {}
    for name in V.VARIANTS:
        st = load_variant(name)
        if st is None:
            log(f"{name}: sin estado; se omite.")
            continue
        st["variant"] = name
        st["daily"] = [x for x in live.get("daily", []) if x["date"] < d][-80:]
        st["day"] = None
        summ, _ = replay_day(st, bars, d, day["fx"], day["close_t"])
        learn_nightly(st, d, tag="torneo")
        st["day"] = None
        st["torneo_dias"] = (st.get("torneo_dias", []) + [[d, summ["ret_pct"], summ["n_trades"], summ["wins"]]])[-KEEP_DAYS:]
        save_variant(name, st)
        hists[name] = st["torneo_dias"]
        log(f"{name}: {summ['ret_pct']:+.2f} % hoy · 40 días {score(hists[name], W_SHORT):+.1f} %")
    titular = live.get("variant") or meta.get("titular") or "actual"
    meta["titular"] = titular
    meta["ultimo"] = d
    meta["dias"] = meta.get("dias", 0) + 1
    since = meta["dias"] - meta.get("dias_ultimo_cambio", -MIN_DAYS_BETWEEN)
    win = pick_champion(hists, titular, since)
    if win:
        st = load_variant(win)
        adopt(live, st, win)
        rec = {"fecha": d, "de": titular, "a": win,
               "r40": {k: round(score(h, W_SHORT), 2) for k, h in hists.items() if h},
               "r120": {k: round(score(h, W_LONG), 2) for k, h in hists.items() if h}}
        meta["cambios"] = meta.get("cambios", []) + [rec]
        meta["titular"] = win
        meta["dias_ultimo_cambio"] = meta["dias"]
        log(f"Cambio de titular: {titular} → {win}")
    save_meta(meta)
    publish(meta, hists, now)
    return win


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "iniciar":
        iniciar()
        # la versión en vivo empieza como "actual" (lo que ya operaba)
        s = load_state()
        if s and not s.get("variant"):
            s["variant"] = "actual"
            save_state(s)
