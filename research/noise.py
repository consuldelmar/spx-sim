"""Estrategia de "zona de ruido" (Zarattini, Aziz y Barbon, 2024), con velas de 5 min.

- σ(t): movimiento medio |cierre(t)/apertura − 1| a esa misma hora en los últimos 14 días.
- Bandas: máx(apertura, cierre de ayer)·(1+σ) y mín(apertura, cierre de ayer)·(1−σ).
- Solo se mira en las horas en punto y las medias (HH:00 y HH:30), desde 30 min tras la apertura.
- Por encima de la banda superior: largo. Por debajo de la inferior: corto.
- Stop dinámico: largo, máx(banda superior, VWAP); corto, mín(banda inferior, VWAP). Se revisa en HH:00/HH:30.
- Todo se cierra al cierre de la sesión.

Uso: python3 -m research.noise spy|ibex [clave=valor ...]
"""
import sys
import numpy as np
import pandas as pd


def load_spy():
    import gzip, json
    raw = json.load(gzip.open("/tmp/rdata/bars6y.json.gz", "rt"))
    df = pd.DataFrame(raw["bars"], columns=["t", "open", "high", "low", "close", "volume"])
    df.index = pd.to_datetime(df["t"], unit="s", utc=True).dt.tz_convert("America/New_York")
    hm = df.index.strftime("%H:%M")
    df = df[(hm >= "09:30") & (hm <= "15:55")]
    return df, "09:30", "15:55", 0.05, 5          # medio spread en $, paso (min)


def load_ibex():
    from research.ibex.load import dk, MAD
    df = dk("/tmp/ibex/dk/espidxeur_m5.csv").tz_convert(MAD)
    hm = df.index.strftime("%H:%M")
    df = df[(hm >= "09:00") & (hm <= "17:25")]
    return df, "09:00", "17:25", 2.5, 5


def prepare(df, first, last):
    df = df.copy()
    df["date"] = df.index.date
    df["hm"] = df.index.strftime("%H:%M")
    full = df.groupby("date").size()
    n_full = full.max()
    good = full[full >= n_full - 3].index
    df = df[df["date"].isin(good)]
    C = df.pivot_table(index="date", columns="hm", values="close")
    H = df.pivot_table(index="date", columns="hm", values="high")
    L = df.pivot_table(index="date", columns="hm", values="low")
    O = df.groupby("date")["open"].first()
    V = df.pivot_table(index="date", columns="hm", values="volume").fillna(0)
    C = C.ffill(axis=1); H = H.fillna(C); L = L.fillna(C)
    tp = (H + L + C) / 3
    vwap = (tp * V).cumsum(axis=1) / V.cumsum(axis=1).replace(0, np.nan)
    vwap = vwap.fillna(C)
    move = (C.div(O, axis=0) - 1).abs()
    sigma = move.rolling(14, min_periods=14).mean().shift(1)
    prev_close = C.iloc[:, -1].shift(1)
    return C, H, L, O, vwap, sigma, prev_close


def run(market="spy", lev=3.0, vol_target=0.0, max_lev=5.0, stop="vwap", band_mult=1.0, start_check=30,
        every=30, budget=1000.0, half=None, allow_reentry=1, min_sigma=0.0):
    df, first, last, half0, step = load_spy() if market == "spy" else load_ibex()
    half = half0 if half is None else half
    C, H, L, O, vwap, sigma, pc = prepare(df, first, last)
    cols = list(C.columns)
    first_min = int(first[:2]) * 60 + int(first[3:])
    checks = [i for i, hm in enumerate(cols)
              if (int(hm[:2]) * 60 + int(hm[3:]) + step - first_min) >= start_check
              and (int(hm[:2]) * 60 + int(hm[3:]) + step) % every == 0 and i < len(cols) - 1]
    daily_ret = C.iloc[:, -1] / C.iloc[:, -1].shift(1) - 1
    vol14 = daily_ret.rolling(14).std().shift(1)
    res = {}
    trades = []
    for d in C.index:
        s = sigma.loc[d]
        if s.isna().all() or np.isnan(pc.loc[d]):
            continue
        o, p = O.loc[d], pc.loc[d]
        ub = max(o, p) * (1 + band_mult * s.values)
        lb = min(o, p) * (1 - band_mult * s.values)
        c = C.loc[d].values; vw = vwap.loc[d].values
        if vol_target > 0 and vol14.loc[d] == vol14.loc[d] and vol14.loc[d] > 0:
            L_ = min(max_lev, vol_target / vol14.loc[d])
        else:
            L_ = lev
        cash, pos, n_entries = budget, None, 0
        for i in checks:
            price = c[i]
            if pos:
                sd = pos["side"]
                if stop == "vwap":
                    st = max(ub[i], vw[i]) if sd > 0 else min(lb[i], vw[i])
                else:  # banda contraria
                    st = lb[i] if sd > 0 else ub[i]
                if (price - st) * sd < 0:
                    ex = price - sd * half
                    pl = sd * pos["q"] * (ex - pos["e"]); cash += pl
                    trades.append((d, sd, pl)); pos = None
            if pos is None and (allow_reentry or n_entries == 0) and s.values[i] >= min_sigma:
                sd = 1 if price > ub[i] else (-1 if price < lb[i] else 0)
                if sd:
                    e = price + sd * half
                    pos = {"side": sd, "e": e, "q": cash * L_ / e}; n_entries += 1
        if pos:
            ex = c[-1] - pos["side"] * half
            pl = pos["side"] * pos["q"] * (ex - pos["e"]); cash += pl; trades.append((d, pos["side"], pl))
        res[d] = cash - budget
    return pd.Series(res), pd.DataFrame(trades, columns=["date", "side", "pnl"])


def report(pnl, tr, label=""):
    pnl.index = pd.to_datetime(pnl.index)
    tr["date"] = pd.to_datetime(tr["date"])
    print(f"\n== {label}")
    rows = []
    for y, g in pnl.groupby(pnl.index.year):
        t = tr[tr.date.dt.year == y]
        wk = g.groupby(g.index.to_period("W")).sum()
        rows.append((y, round(g.sum(), 1), round(100 * (wk > 0).mean(), 0), len(t), round(100 * (t.pnl > 0).mean(), 1) if len(t) else 0))
    for r in rows:
        print(f"  {r[0]}: {r[1]:>8} €  semanas+ {r[2]:>3.0f}%  ops {r[3]:4}  gan {r[4]}%")
    wk = pnl.groupby(pnl.index.to_period("W")).sum()
    cum = pnl.cumsum(); dd = (cum.cummax() - cum).max()
    sh = pnl.mean() / pnl.std() * np.sqrt(252) if pnl.std() > 0 else 0
    print(f"  TOTAL {pnl.sum():.1f} €  media/día {pnl.mean():.2f}  Sharpe {sh:.2f}  caída máx {dd:.0f} €  "
          f"semanas+ {100 * (wk > 0).mean():.0f}%  ops {len(tr)}  gan {100 * (tr.pnl > 0).mean():.1f}%")


if __name__ == "__main__":
    market = sys.argv[1]
    kw = {}
    for a in sys.argv[2:]:
        k, v = a.split("=")
        kw[k] = v if k == "stop" else float(v)
    pnl, tr = run(market, **kw)
    report(pnl, tr, f"{market} {kw}")
