"""Orquestación del modo momentum en vivo: estado, ticks, liquidación, calentamiento y datos para la web."""
import os
from datetime import datetime, timedelta, timezone

from . import momentum as MO
from .data import ET, et_date, group_by_day, vix_history
from .storage import DATA_DIR, STATE_DIR, read_json, write_json

P_STATE = os.path.join(STATE_DIR, "momentum.json")
P_DAY = os.path.join(STATE_DIR, "mom_day.json")
P_ROWS = os.path.join(STATE_DIR, "mom_rows.json")


def log(*a):
    print(datetime.now(ET).strftime("%H:%M:%S"), "[momentum]", *a, flush=True)


def load():
    s = read_json(P_STATE) or {"capital": MO.START_CAPITAL, "warmed": False, "model": None, "prof": []}
    s["day"] = read_json(P_DAY)
    s["rows"] = read_json(P_ROWS, [])
    return s


def save(s, rows_dirty=False):
    core = {k: v for k, v in s.items() if k not in ("day", "rows")}
    write_json(P_STATE, core, compact=False)
    write_json(P_DAY, s.get("day"))
    if rows_dirty or not os.path.exists(P_ROWS):
        write_json(P_ROWS, s.get("rows", []))


def _vix_prev(vix, date):
    ks = sorted(k for k in vix if k < date)
    return (vix[ks[-1]] if ks else None), (vix[ks[-2]] if len(ks) > 1 else None)


def _open_t(date):
    return int(datetime.fromisoformat(date).replace(hour=9, minute=30, tzinfo=ET).timestamp())


def warmup(client, now):
    log("Calentamiento: descargando ~6 años de velas de SPY y el VIX…")
    start = datetime(2020, 7, 1, tzinfo=timezone.utc)
    today = et_date(now)
    bars = [b for b in client.bars(start, datetime.fromtimestamp(now, timezone.utc)) if et_date(b["t"]) < today]
    vix = vix_history()
    g = group_by_day(bars)
    days = [(d, g[d]) for d in sorted(g)]
    summ, trades, rows, prof, _ = MO.replay(days, vix, log=log)
    s = {"capital": MO.START_CAPITAL, "warmed": True, "prof": prof, "rows": rows, "day": None,
         "model": MO.train(rows, today[:7] + "-01"), "vix": {k: vix[k] for k in sorted(vix)[-10:]},
         "warmup": {"from": summ[0]["date"], "to": summ[-1]["date"], "days": len(summ),
                    "end_capital": round(summ[-1]["end_eur"], 2), "ran_at": now}}
    years = {}
    for x in summ:
        y = x["date"][:4]
        years.setdefault(y, {"start": x["start_eur"], "days": 0, "ops": 0, "wins": 0})
        years[y]["end"] = x["end_eur"]; years[y]["days"] += 1
        years[y]["ops"] += x["n_trades"]; years[y]["wins"] += x["wins"]
    write_json(os.path.join(DATA_DIR, "mom_backtest.json"), {
        "days": [[x["date"], round(x["end_eur"], 2), x["n_trades"], x["wins"], round(x["base_ret_pct"], 3)] for x in summ],
        "years": years, "trades": len(trades), "wins": sum(1 for t in trades if t["pnl_eur"] > 0),
        "breakouts": len(rows), "lev": MO.LEV, "thr": MO.THR})
    log(f"Calentamiento hecho: {len(summ)} días, 1.000 € → {summ[-1]['end_eur']:.0f} € en la simulación histórica")
    return s


def _settle(s, client, now):
    d = s["day"]
    bars = [b for b in client.bars(datetime.fromtimestamp(d["open_t"] - 600, timezone.utc),
                                   datetime.fromtimestamp(d["open_t"] + 8 * 3600, timezone.utc))
            if et_date(b["t"]) == d["date"]]
    model = s.get("model")
    for b in bars:
        if b["t"] > d["seen"]:
            MO.process_bar(d, b, model); d["seen"] = b["t"]
    if not bars:
        log("Sin velas del día: se descarta.")
        s["day"] = None
        return
    summ, rows = MO.settle(d, bars[-1]["c"], bars[-1]["t"] + 300)
    s["capital"] = d["cash"]
    s["rows"] = s.get("rows", []) + rows
    s["prof"] = (s.get("prof", []) + [MO.profile(bars, d["open_t"])])[-(MO.LOOKBACK + 10):]
    days = read_json(os.path.join(DATA_DIR, "mom_days.json"), [])
    days = [x for x in days if x["date"] != summ["date"]] + [summ]
    write_json(os.path.join(DATA_DIR, "mom_days.json"), days)
    tr = read_json(os.path.join(DATA_DIR, "mom_trades.json"), [])
    tr = [t for t in tr if t["date"] != d["date"]] + d["trades"]
    write_json(os.path.join(DATA_DIR, "mom_trades.json"), tr)
    log(f"Día {d['date']} liquidado: {summ['start_eur']:.2f} € → {summ['end_eur']:.2f} € ({summ['ret_pct']:+.2f} %)")
    return True


def tick(client, clock, now, nightly=False):
    s = load()
    if not s.get("warmed"):
        s = warmup(client, now)
        save(s, rows_dirty=True)
    rows_dirty = False
    today = et_date(now)
    d = s.get("day")
    if d and not d["settled"] and (d["date"] != today or now >= d["close_t"]):
        rows_dirty = bool(_settle(s, client, now))
    if clock["is_open"] and not nightly:
        if not s.get("day") or s["day"]["date"] != today:
            ensure_prof(s, client, today, now)
            try:
                vix = vix_history()
                s["vix"] = {k: vix[k] for k in sorted(vix)[-10:]}
            except Exception as e:  # noqa: BLE001
                log("VIX no disponible, uso el último conocido:", e)
                vix = s.get("vix", {})
            vp, vp2 = _vix_prev(vix, today)
            ctx = MO.day_context(s.get("prof", []), vp, vp2)
            month = today[:7]
            if not s.get("model") or s["model"].get("trained_for") != month:
                s["model"] = MO.train(s.get("rows", []), month + "-01")
                log("Modelo reentrenado con", s["model"]["n"] if s["model"] else 0, "rupturas")
            if ctx is None:
                log("Falta historia para calcular la zona de ruido")
            else:
                s["day"] = MO.new_day(today, _open_t(today), ctx, s["capital"])
                s["day"]["close_t"] = clock["next_close"]
                log(f"Nuevo día {today}: capital {s['capital']:.2f} € × {s['day']['lev']:g} · VIX {vp}")
        d = s.get("day")
        if d and d["date"] == today and not d["settled"]:
            bars = [b for b in client.bars(datetime.fromtimestamp(d["open_t"] - 600, timezone.utc),
                                           datetime.fromtimestamp(now, timezone.utc))
                    if et_date(b["t"]) == today and b["t"] + 300 <= now]
            for b in bars:
                if b["t"] > d["seen"]:
                    MO.process_bar(d, b, s.get("model")); d["seen"] = b["t"]
            pos = d["real"]
            log(f"capital {d['cash']:.2f} €  rupturas {len(d['breakouts'])}  "
                f"posición {'—' if not pos else ('LARGO' if pos['side'] > 0 else 'CORTO')}")
    save(s, rows_dirty=rows_dirty)
    publish(s, now, clock["is_open"])


def ensure_prof(s, client, today, now):
    """Completa los perfiles diarios si faltan días (p. ej., si el agente no se ejecutó)."""
    prof = s.get("prof", [])
    last = prof[-1]["date"] if prof else None
    start = datetime.fromtimestamp(now, timezone.utc) - timedelta(days=40)
    if last:
        start = max(start, datetime.fromisoformat(last).replace(tzinfo=ET) + timedelta(days=1))
    end = datetime.fromisoformat(today).replace(tzinfo=ET)
    if start >= end:
        return
    g = group_by_day([b for b in client.bars(start, end) if et_date(b["t"]) < today])
    added = 0
    for d in sorted(g):
        if (not last or d > last) and len(g[d]) >= 75:
            prof.append(MO.profile(g[d], _open_t(d))); added += 1
    s["prof"] = prof[-(MO.LOOKBACK + 10):]
    if added:
        log(f"Perfiles diarios completados (+{added})")


def publish(s, now, market_open):
    d = s.get("day")
    live = {"updated": now, "market_open": market_open, "capital": round(s.get("capital", MO.START_CAPITAL), 4),
            "start_capital": MO.START_CAPITAL, "lev": (d or {}).get("lev", MO.LEV), "lev_max": MO.LEV,
            "vol_k": MO.VOL_K, "vol_from": MO.VOL_FROM, "thr": MO.THR, "day": None}
    if d:
        price = d["bars"][-1][4] if d["bars"] else None
        r = d["real"]
        unreal = r["side"] * r["qty"] * ((price - r["side"] * MO.HALF) - r["entry"]) if (r and price) else 0.0
        o, p = d["o"], d["ctx"]["p"]
        bands = []
        if o:
            for slot in MO.SLOTS:
                sg = d["sigma"].get(str(slot))
                if sg is not None:
                    bands.append([d["open_t"] + slot * 60 - 300, round(max(o, p) * (1 + sg), 3),
                                  round(min(o, p) * (1 - sg), 3)])
        live["day"] = {
            "date": d["date"], "open_t": d["open_t"], "close_t": d.get("close_t"), "settled": d["settled"],
            "start": round(d["start"], 4), "equity": round(d["cash"] + unreal, 4), "price": price,
            "bars": d["bars"], "bands": bands, "breakouts": d["breakouts"], "trades": d["trades"],
            "vix": d["ctx"].get("vix"), "prev_close": p,
            # para la vista en directo (la web recalcula bandas, VWAP y probabilidad al segundo)
            "ctx": d["ctx"], "o": d["o"], "sigma": d["sigma"], "n_ent": d["n_ent"],
            "first30": d["closes"].get("30"), "pv": d["pv"], "vv": d["vv"], "seen": d["seen"],
            "base_side": d["base"]["side"] if d["base"] else 0,
            "position": None if not r else {"side": "long" if r["side"] > 0 else "short", "entry": round(r["entry"], 3),
                                            "t": r["t"], "p": r["p"], "unreal": round(unreal, 4),
                                            "qty": r["qty"], "cash": d["cash"]}}
    write_json(os.path.join(DATA_DIR, "mom_live.json"), live)
    m = s.get("model") or {}
    write_json(os.path.join(DATA_DIR, "mom_model.json"), {
        "updated": now, "feats": MO.FEATS, "labels": MO.LABELS, "w": m.get("w"), "b": m.get("b"),
        "mu": m.get("mu"), "sd": m.get("sd"), "half": MO.HALF,
        "trained_for": m.get("trained_for"), "n": m.get("n"), "win_rate": m.get("win_rate"),
        "thr": MO.THR, "lev": MO.LEV, "vol_k": MO.VOL_K, "vol_from": MO.VOL_FROM,
        "rows": len(s.get("rows", [])), "warmup": s.get("warmup")})
    for fn in ("mom_days.json", "mom_trades.json"):
        if not os.path.exists(os.path.join(DATA_DIR, fn)):
            write_json(os.path.join(DATA_DIR, fn), [])
