"""Prueba sistemática de salidas (stop loss, take profit, stop dinámico) del modo momentum
con el mismo motor que opera en vivo (bot/momentum.py), en 2012–2026.

Uso: python3 -m research.exit_grid fuente salida.json [i/n]
  fuente: cfd (S&P 500 Dukascopy, 2011–2026) o spy (Alpaca IEX, 2020–2026)
  i/n: reparte la rejilla entre procesos (p. ej. 0/2 y 1/2)
"""
import gzip, json, math, sys, time
import numpy as np

sys.path.insert(0, ".")
from bot import momentum as MO  # noqa: E402
from bot.data import et_date  # noqa: E402


def fit_logit_np(X, y, C_=MO.LOGIT_C, iters=25):
    """Mismo algoritmo que MO.fit_logit (Newton, escalado, L2), con numpy para que vaya rápido."""
    X = np.asarray(X, float); y = np.asarray(y, float)
    mu = X.mean(0); sd = X.std(0); sd[sd == 0] = 1.0
    Z = np.hstack([(X - mu) / sd, np.ones((len(X), 1))])
    w = np.zeros(Z.shape[1]); reg = np.ones(Z.shape[1]); reg[-1] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(Z @ w, -30, 30)))
        g = C_ * Z.T @ (p - y) + reg * w
        H = C_ * (Z * (p * (1 - p))[:, None]).T @ Z + np.diag(reg)
        step = np.linalg.solve(H, g); w -= step
        if np.abs(step).max() < 1e-7:
            break
    return {"mu": mu.tolist(), "sd": sd.tolist(), "w": w[:-1].tolist(), "b": float(w[-1])}


MO.fit_logit = fit_logit_np


def load_days(src):
    if src == "spy":
        raw = json.load(gzip.open("/tmp/rdata/bars6y.json.gz", "rt"))
        bars = [{"t": b[0], "o": b[1], "h": b[2], "l": b[3], "c": b[4], "v": b[5]} for b in raw["bars"]]
        half = MO.C.HALF_SPREAD_SPY
    else:
        import pandas as pd
        df = pd.read_csv("/tmp/dkx/dk/usa500idxusd_m5.csv")
        ts = pd.to_datetime(df["timestamp"], unit="ms", utc=True).dt.tz_convert("America/New_York")
        hm = ts.dt.strftime("%H:%M")
        m = (hm >= "09:30") & (hm <= "15:55") & (ts.dt.weekday < 5)
        df = df[m]; ts = ts[m]
        bars = [{"t": int(t.timestamp()), "o": o, "h": h, "l": l, "c": c, "v": v}
                for t, o, h, l, c, v in zip(ts, df.open, df.high, df.low, df.close, df.volume)]
        half = None  # coste proporcional: equivale a 1 punto por operación con el S&P en ~6.800
    by = {}
    for b in bars:
        by.setdefault(et_date(b["t"]), []).append(b)
    return [(d, by[d]) for d in sorted(by)], half


def metrics(summ, a, b):
    s = [x for x in summ if a <= x["date"] < b]
    if not s:
        return {}
    r = np.array([x["ret_pct"] / 100 for x in s])
    eq = np.cumprod(1 + r)
    dd = (eq / np.maximum.accumulate(eq) - 1).min()
    years = len(r) / 252
    dates = [x["date"] for x in s]
    import pandas as pd
    ser = pd.Series(r, index=pd.to_datetime(dates))
    wk = ser.groupby(ser.index.to_period("W")).apply(lambda v: np.prod(1 + v) - 1)
    yr = ser.groupby(ser.index.year).apply(lambda v: np.prod(1 + v) - 1)
    ops = sum(x["n_trades"] for x in s); wins = sum(x["wins"] for x in s)
    return {"cagr": round(100 * (eq[-1] ** (1 / years) - 1), 1), "x": round(float(eq[-1]), 2),
            "sharpe": round(r.mean() / r.std() * math.sqrt(252), 2) if r.std() > 0 else 0,
            "dd": round(100 * dd, 1), "sem+": round(100 * (wk > 0).mean()), "anos+": f"{int((yr > 0).sum())}/{len(yr)}",
            "peor_ano": round(100 * yr.min(), 1), "ops": ops, "gan": round(100 * wins / max(ops, 1), 1)}


GRID = []
for trail, every in (("vwap_band", 30), ("vwap_band", 5), ("band", 30), ("band", 5), ("none", 30)):
    for sl in (0.0, 0.5, 1.0):
        for tp in (0.0, 1.5, 3.0):
            GRID.append({"trail": trail, "trail_every": every, "sl_k": sl, "tp_k": tp})


def main():
    src, out = sys.argv[1], sys.argv[2]
    part = sys.argv[3] if len(sys.argv) > 3 else "0/1"
    i, n = map(int, part.split("/"))
    days, half = load_days(src)
    if half is None:
        MO.HALF_FRAC = 0.000074
    else:
        MO.HALF = half
    import bot.momentum as M2
    vix = {k: v for k, v in json.load(open("/tmp/dkx/vix.json")).items()}
    res = []
    t0 = time.time()
    for k, cfg in enumerate(GRID):
        if k % n != i:
            continue
        MO.EXIT.update(cfg)
        for filt in (False, True):
            M2.THR = 0.35 if filt else 0.0
            summ, trades, rows, _, _ = MO.replay(days, vix, walk_start="2013-01" if filt else "9999-99")
            res.append({"cfg": dict(cfg), "filtro": filt,
                        "dev": metrics(summ, "2012-01-01", "2020-01-01"),
                        "test": metrics(summ, "2020-01-01", "2099-01-01"),
                        "ult3": metrics(summ, "2024-01-01", "2099-01-01")})
            print(k, cfg, filt, res[-1]["dev"].get("sharpe"), res[-1]["test"].get("sharpe"), round(time.time() - t0), flush=True)
    json.dump(res, open(out, "w"))


if __name__ == "__main__":
    main()
