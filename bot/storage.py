"""Lectura/escritura del estado (repartido en ficheros pequeños para no inflar el repositorio)."""
import json
import os

from .engine import new_state

ROOT = os.environ.get("SPX_SIM_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(ROOT, "state")
DATA_DIR = os.path.join(ROOT, "docs", "data")


def _p(*a):
    return os.path.join(*a)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path, obj, compact=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_state():
    core = read_json(_p(STATE_DIR, "core.json"))
    if core is None:
        return new_state()
    core["samples"] = read_json(_p(STATE_DIR, "samples.json"), [])
    core["day"] = read_json(_p(STATE_DIR, "day.json"), None)
    core["daily"] = read_json(_p(STATE_DIR, "daily.json"), [])
    core["params_history"] = read_json(_p(STATE_DIR, "history.json"), [])
    core["phist"] = read_json(_p(STATE_DIR, "phist.json"), [])
    return core


def save_state(state):
    split = ("samples", "day", "_samples_dirty", "daily", "params_history", "phist", "_phist_dirty")
    core = {k: v for k, v in state.items() if k not in split}
    write_json(_p(STATE_DIR, "core.json"), core, compact=False)
    write_json(_p(STATE_DIR, "day.json"), state.get("day"))
    write_json(_p(STATE_DIR, "daily.json"), state.get("daily", []))
    write_json(_p(STATE_DIR, "history.json"), state.get("params_history", []))
    if state.get("_phist_dirty") or not os.path.exists(_p(STATE_DIR, "phist.json")):
        write_json(_p(STATE_DIR, "phist.json"), state.get("phist", []))
        state["_phist_dirty"] = False
    if state.get("_samples_dirty") or not os.path.exists(_p(STATE_DIR, "samples.json")):
        write_json(_p(STATE_DIR, "samples.json"), state.get("samples", []))
        state["_samples_dirty"] = False


def append_history(kind, day_summary, trades):
    """kind: 'live' o 'backtest'. Guarda el resumen del día y sus operaciones."""
    fn_days = _p(DATA_DIR, "days.json" if kind == "live" else "backtest_days.json")
    fn_tr = _p(DATA_DIR, "trades.json" if kind == "live" else "backtest_trades.json")
    days = read_json(fn_days, [])
    days = [d for d in days if d["date"] != day_summary["date"]] + [day_summary]
    days.sort(key=lambda d: d["date"])
    write_json(fn_days, days)
    tr = read_json(fn_tr, [])
    tr = [t for t in tr if t["date"] != day_summary["date"]] + trades
    tr.sort(key=lambda t: t["entry_t"])
    write_json(fn_tr, tr)
