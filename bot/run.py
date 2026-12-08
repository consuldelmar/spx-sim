"""Punto de entrada. Uso:

    python -m bot.run tick      # cada 5 min en horario de mercado (GitHub Actions)
    python -m bot.run nightly   # tras el cierre: liquida el día y aprende
    python -m bot.run warmup    # entrena con los últimos ~70 días de historia
"""
import sys
from datetime import datetime, timedelta, timezone

from . import config as C
from .data import (Alpaca, aggregate_daily, day_open_ts, default_close, et_date,
                   fx_for, fx_series, fx_today, ET)
from .engine import Engine, new_state
from .learn import nightly as learn_nightly
from .storage import (DATA_DIR, append_history, load_state, save_state, write_json)
from . import publish

import os


def _dt(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc)


def _day_index(bars, d):
    ids = [i for i, b in enumerate(bars) if et_date(b["t"]) == d]
    return ids


def _ctx(bars, start, i):
    lo = max(0, min(start, i + 1 - 60))
    return bars[lo:i + 1], start - lo


def log(*a):
    print(datetime.now(ET).strftime("%H:%M:%S"), *a, flush=True)


# ------------------------------------------------------------------ calentamiento
def replay_day(state, bars, d, fx, close_t):
    ids = _day_index(bars, d)
    eng = Engine(state)
    eng.start_day(d, fx, bars[ids[0]]["t"], close_t)
    for i in ids:
        ctx, ds = _ctx(bars, ids[0], i)
        b = bars[i]
        x, atr = eng.on_bar(b, ctx, ds)
        eng.decide(b["c"], b["t"] + C.BAR_SEC, ctx, ds, x, atr)
    last = bars[ids[-1]]
    return eng.end_day(last["c"], max(close_t, last["t"] + C.BAR_SEC))


def warmup(client, now):
    log("Calentamiento: descargando historia…")
    start = _dt(now) - timedelta(days=int((C.WARMUP_TRADING_DAYS + C.WARMUP_CONTEXT_DAYS) * 1.5) + 10)
    today = et_date(now)
    bars = [b for b in client.bars(start, _dt(now)) if et_date(b["t"]) < today]
    daily_all = aggregate_daily(bars)
    try:
        close_map = client.calendar(daily_all[0]["date"], today)
    except Exception:  # noqa: BLE001
        close_map = {}
    days = {}
    for b in bars:
        days.setdefault(et_date(b["t"]), []).append(b)
    for d, bl in days.items():
        close_map.setdefault(d, default_close(bl))
    dates = [x["date"] for x in daily_all]
    replay = dates[C.WARMUP_CONTEXT_DAYS:][-C.WARMUP_TRADING_DAYS:]
    log(f"Velas: {len(bars)} · días de contexto: {len(dates) - len(replay)} · días a simular: {len(replay)}")
    fxs = fx_series(replay[0], today) if replay else {}

    state = new_state()
    all_days, all_trades = [], []
    end_idx = {}
    for i, b in enumerate(bars):
        end_idx[et_date(b["t"])] = i + 1
    for k, d in enumerate(replay):
        state["daily"] = [x for x in daily_all if x["date"] < d][-80:]
        state["day"] = None
        summ, trades = replay_day(state, bars, d, fx_for(fxs, d), close_map[d])
        state["daily"] = [x for x in daily_all if x["date"] <= d][-80:]
        if k >= 4:
            rec = learn_nightly(state, d, tag="calentamiento")
            if rec:
                summ["learned"] = {"obj_before": rec["obj_before"], "obj_best": rec["obj_best"]}
        summ["params_next"] = dict(state["params"])
        all_days.append(summ)
        all_trades.extend(trades)
        log(f"{d}  {summ['pnl_eur']:+.2f} €  ops={summ['n_trades']}  "
            f"acierto={summ['wins']}/{summ['n_trades']}  B&H={summ['bh_eur']:+.2f} €")
    state["day"] = None
    state["daily"] = daily_all[-80:]
    state["capital"] = C.DAILY_BUDGET_EUR   # en vivo se empieza de nuevo con 1.000 €
    state["warmed"] = True
    state["warmup_info"] = {"from": replay[0] if replay else None, "to": replay[-1] if replay else None,
                            "days": len(replay), "ran_at": now}
    state["_samples_dirty"] = True
    write_json(os.path.join(DATA_DIR, "backtest_days.json"), all_days)
    write_json(os.path.join(DATA_DIR, "backtest_trades.json"), all_trades)
    log("Calentamiento terminado.")
    return state


# ------------------------------------------------------------------ día en vivo
def ensure_daily(state, client, today, now):
    daily = state.get("daily") or []
    last = daily[-1]["date"] if daily else None
    start = (datetime.fromisoformat(last) + timedelta(days=1)).replace(tzinfo=ET) if last \
        else _dt(now) - timedelta(days=90)
    end = datetime.fromisoformat(today).replace(tzinfo=ET)
    if start >= end:
        return
    bars = client.bars(start, end)
    new = [x for x in aggregate_daily(bars) if x["date"] < today and (not last or x["date"] > last)]
    if new:
        state["daily"] = (daily + new)[-80:]
        log(f"Histórico diario actualizado (+{len(new)} días)")


def settle(state, client, now):
    """Cierra el día: revisa stops en las velas que falten y liquida al cierre."""
    day = state["day"]
    eng = Engine(state)
    o, c = day["open_t"], day["close_t"]
    bars = client.bars(_dt(o) - timedelta(days=5), _dt(min(now, c + 3600)))
    ids = _day_index(bars, day["date"])
    for i in ids:
        if bars[i]["t"] > day["last_bar_t"]:
            ctx, ds = _ctx(bars, ids[0], i)
            eng.on_bar(bars[i], ctx, ds)
    if ids:
        last_px = bars[ids[-1]]["c"]
    elif day.get("last"):
        last_px = day["last"]["price"]
    else:
        last_px = None
    if last_px is None:
        log("Sin datos del día; se descarta.")
        state["day"] = None
        return None
    summ, trades = eng.end_day(last_px, c)
    append_history("live", summ, trades)
    if ids:
        agg = aggregate_daily([bars[i] for i in ids])[0]
        state["daily"] = [x for x in state.get("daily", []) if x["date"] != agg["date"]] + [agg]
        state["daily"] = state["daily"][-80:]
    log(f"Día {summ['date']} liquidado: {summ['pnl_eur']:+.2f} € en {summ['n_trades']} operaciones")
    return summ


def tick():
    client = Alpaca()
    clock = client.clock()
    import json
    with open("/tmp/spx_clock.json", "w") as f:  # lo usa el flujo para programar la siguiente ejecución
        json.dump(clock, f)
    try:
        _tick_conservative(client, clock)
    finally:
        _momentum(client, clock)
    if not clock["is_open"]:
        # tras el cierre, el aprendizaje nocturno se hace aquí mismo (si ya se hizo, no repite nada)
        _nightly_conservative(client, clock)


def _momentum(client, clock, nightly=False):
    from . import mom_run
    try:
        mom_run.tick(client, clock, clock["now"], nightly=nightly)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        log("Error en el modo momentum:", e)
        raise


def _tick_conservative(client, clock):
    now = clock["now"]
    state = load_state()
    if not state.get("warmed"):
        state = warmup(client, now)
    today = et_date(now)
    day = state.get("day")
    if day and not day["settled"] and (day["date"] != today or now >= day["close_t"]):
        settle(state, client, now)

    if not clock["is_open"]:
        log("Mercado cerrado.")
        save_state(state)
        publish.all(state, now, market_open=False)
        return

    eng = Engine(state)
    if not state.get("day") or state["day"]["date"] != today:
        ensure_daily(state, client, today, now)
        fx = fx_today(fallback=state.get("last_fx", 1.08))
        state["last_fx"] = fx
        eng.start_day(today, fx, day_open_ts(today), clock["next_close"])
        cap = state.get("capital", C.DAILY_BUDGET_EUR)
        log(f"Nuevo día {today}: {cap:.2f} € = {cap * fx:.2f} $ (EUR/USD {fx:.4f})")

    d = state["day"]
    bars = [b for b in client.bars(_dt(now) - timedelta(days=5), _dt(now)) if b["t"] + C.BAR_SEC <= now]
    ids = _day_index(bars, today)
    for i in ids:
        if bars[i]["t"] > d["last_bar_t"]:
            ctx, ds = _ctx(bars, ids[0], i)
            eng.on_bar(bars[i], ctx, ds)
    try:
        price, pt = client.last_price()
        if pt < now - 900 and ids:
            price = bars[ids[-1]]["c"]
    except Exception:  # noqa: BLE001
        price = bars[ids[-1]]["c"] if ids else None
    if ids and price:
        ctx, ds = _ctx(bars, ids[0], len(bars) - 1)
        p = eng.decide(price, now, ctx, ds)
        pos = d["trader"]["pos"]
        log(f"SPY {price:.2f}  P(sube)={p:.3f}  posición={'—' if not pos else ('LARGO' if pos['side'] > 0 else 'CORTO')}"
            f"  ops hoy={len(d['trader']['trades'])}")
    eng.save_model()
    save_state(state)
    publish.all(state, now, market_open=True)


def nightly():
    client = Alpaca()
    clock = client.clock()
    try:
        _nightly_conservative(client, clock)
    finally:
        _momentum(client, clock, nightly=True)


def _nightly_conservative(client, clock):
    now = clock["now"]
    state = load_state()
    if not state.get("warmed"):
        state = warmup(client, now)
    today = et_date(now)
    day = state.get("day")
    if day and not day["settled"] and (day["date"] != today or now >= day["close_t"]):
        settle(state, client, now)
    day = state.get("day")
    if day and day["settled"] and state.get("last_nightly") != day["date"]:
        rec = learn_nightly(state, day["date"])
        state["last_nightly"] = day["date"]
        if rec:
            log(f"Aprendizaje: objetivo {rec['obj_before']} → mejor {rec['obj_best']}; "
                f"parámetros nuevos {rec['after']}")
        try:  # torneo de versiones (bot/torneo.py): no debe impedir el resto de la noche
            from . import torneo
            win = torneo.nightly(state, client, now)
            if win:
                log(f"Torneo: a partir de mañana opera la versión «{win}»")
        except Exception as e:  # noqa: BLE001
            log(f"Torneo: error {e!r}")
    save_state(state)
    publish.all(state, now, market_open=clock["is_open"])


def warmup_cmd(force=False):
    client = Alpaca()
    clock = client.clock()
    state = load_state()
    if state.get("warmed") and not force:
        log("Ya estaba calentado (usa 'warmup force' para repetir).")
        return
    state = warmup(client, clock["now"])
    save_state(state)
    publish.all(state, clock["now"], market_open=clock["is_open"])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tick"
    if cmd == "tick":
        tick()
    elif cmd == "nightly":
        nightly()
    elif cmd == "warmup_momentum":
        from . import mom_run
        cl = Alpaca(); ck = cl.clock()
        st = mom_run.warmup(cl, ck["now"]); mom_run.save(st, rows_dirty=True); mom_run.publish(st, ck["now"], ck["is_open"])
    elif cmd == "warmup":
        warmup_cmd(force=len(sys.argv) > 2 and sys.argv[2] == "force")
    else:
        sys.exit(f"Comando desconocido: {cmd}")
