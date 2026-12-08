"""Genera los JSON que lee la web (docs/data)."""
import os

from . import config as C
from . import features as F
from . import variants as V
from .engine import equity
from .storage import DATA_DIR, write_json


def live(state, now, market_open):
    d = state.get("day")
    out = {"updated": now, "market_open": market_open, "symbol": C.SYMBOL, "day": None}
    if d:
        tr = d["trader"]
        price = (d.get("last") or {}).get("price") or (d["bars"][-1][4] if d["bars"] else None)
        eq = equity(tr, price) if price else tr["cash"]
        pos = tr["pos"]
        out["day"] = {
            "date": d["date"], "fx": d["fx"], "open_t": d["open_t"], "close_t": d["close_t"],
            "settled": d["settled"], "price": price,
            "equity_eur": round(eq / d["fx"], 4),
            "pnl_eur": round(eq / d["fx"] - d.get("start_eur", C.DAILY_BUDGET_EUR), 4),
            "start_eur": round(d.get("start_eur", C.DAILY_BUDGET_EUR), 4),
            "bars": d["bars"], "ticks": d["ticks"][-200:], "trades": tr["trades"],
            "position": None if not pos else {
                "side": "long" if pos["side"] > 0 else "short", "entry": round(pos["entry"], 4),
                "entry_t": pos["entry_t"], "stop": round(pos["stop"], 4), "tp": round(pos["tp"], 4),
                "p_up": pos["p_up"], "why": pos["why"], "trailed": pos["trailed"],
                "unreal_eur": round((eq - tr["cash"]) / d["fx"], 4), "strategy": pos.get("strategy", "intradia")},
            "last": d.get("last"), "eod": d.get("eod"),
            "pred": d["pred"],
        }
    write_json(os.path.join(DATA_DIR, "live.json"), out)


def model(state, now):
    m = state["model"]
    out = {
        "updated": now, "names": F.NAMES, "labels": F.LABELS, "w": m["w"], "b": m["b"],
        "updates": m.get("n", 0), "params": state["params"], "defaults": C.DEFAULT_PARAMS,
        "history": state.get("params_history", [])[-250:], "pred_total": state.get("pred_total"),
        "samples": len(state.get("samples", [])), "warmup": state.get("warmup_info"),
        "eod_hist": state.get("eod_hist", [])[-60:],
        "capital": round(state.get("capital", C.DAILY_BUDGET_EUR), 4), "compuesto": True,
        "variant": state.get("variant") or "actual", "variant_name": V.get(state)["nombre"],
        "config": {"budget_eur": C.DAILY_BUDGET_EUR, "leverage": C.LEVERAGE, "spread_points": C.SPREAD_POINTS, "label_mode": C.LABEL_MODE,
                   "search_days": C.SEARCH_DAYS},
    }
    write_json(os.path.join(DATA_DIR, "model.json"), out)


def all(state, now, market_open):  # noqa: A001
    live(state, now, market_open)
    model(state, now)
    for fn in ("days.json", "trades.json", "backtest_days.json", "backtest_trades.json"):
        p = os.path.join(DATA_DIR, fn)
        if not os.path.exists(p):
            write_json(p, [])
