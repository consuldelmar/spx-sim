"""Resume resultados de varios backtests por ventana (desarrollo / prueba).
Uso: python3 -m research.report CORTE_FECHA fichero1.json fichero2.json ...
"""
import json
import math
import sys


def metrics(days, trades):
    if not days:
        return {}
    p = [d["pnl_eur"] for d in days]
    tot = sum(p)
    m = tot / len(p)
    sd = math.sqrt(sum((x - m) ** 2 for x in p) / max(1, len(p) - 1))
    cum = peak = dd = 0.0
    for x in p:
        cum += x; peak = max(peak, cum); dd = max(dd, peak - cum)
    w = [t["pnl_eur"] for t in trades if t["pnl_eur"] > 0]
    l = [t["pnl_eur"] for t in trades if t["pnl_eur"] <= 0]
    pn = sum(d["pred_n"] for d in days); po = sum(d["pred_ok"] for d in days)
    return {"dias": len(p), "total": round(tot, 1), "media": round(m, 2),
            "sharpe": round(m / sd * math.sqrt(252), 2) if sd else 0,
            "dd": round(dd, 1), "ops": len(trades), "ops_dia": round(len(trades) / len(p), 1),
            "gan%": round(100 * len(w) / len(trades), 1) if trades else 0,
            "pf": round(sum(w) / -sum(l), 2) if l and sum(l) else 0,
            "pred%": round(100 * po / pn, 1) if pn else 0,
            "dias+%": round(100 * sum(1 for x in p if x > 0) / len(p), 0),
            "bh": round(sum(d["bh_eur"] for d in days), 1)}


def split(r, cut, lo=None):
    dd = [d for d in r["days"] if d["date"] < cut and (lo is None or d["date"] >= lo)]
    dt = [d for d in r["days"] if d["date"] >= cut]
    sd = {d["date"] for d in dd}; st = {d["date"] for d in dt}
    return (metrics(dd, [t for t in r["trades"] if t["date"] in sd]),
            metrics(dt, [t for t in r["trades"] if t["date"] in st]))


if __name__ == "__main__":
    cut = sys.argv[1]
    lo = None
    files = sys.argv[2:]
    if files and files[0].startswith("lo="):
        lo = files[0][3:]; files = files[1:]
    keys = ["dias", "total", "media", "sharpe", "dd", "ops_dia", "gan%", "pf", "pred%", "dias+%", "bh"]
    for f in files:
        r = json.load(open(f))
        dev, test = split(r, cut, lo)
        name = " ".join(r["overrides"]) or "base"
        print(f"\n== {f}  [{name}]")
        print("  ventana   " + " ".join(f"{k:>7}" for k in keys))
        for lab, m in (("desarrollo", dev), ("prueba", test)):
            print(f"  {lab:10}" + " ".join(f"{m.get(k, ''):>7}" for k in keys))
