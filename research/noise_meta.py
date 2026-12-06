"""Meta-aprendizaje sobre la zona de ruido: un modelo aprende de los aciertos y errores pasados de la
estrategia y decide qué rupturas tomar (solo las "claras"). Walk-forward mensual.

Uso: python3 -m research.noise_meta [coste_pts]
"""
import sys
import numpy as np
import pandas as pd

import research.noise as N
from research.ibex.load import yahoo_daily


def collect(half=0.05, band_mult=1.0, every=30):
    df, first, last, _, step = N.load_spy()
    C, H, L, O, vwap, sigma, pc = N.prepare(df, first, last)
    cols = list(C.columns)
    fm = int(first[:2]) * 60 + int(first[3:])
    checks = [i for i, hm in enumerate(cols) if (int(hm[:2]) * 60 + int(hm[3:]) + step - fm) >= 30
              and (int(hm[:2]) * 60 + int(hm[3:]) + step) % every == 0 and i < len(cols) - 1]
    dret = C.iloc[:, -1] / C.iloc[:, -1].shift(1) - 1
    vol14 = dret.rolling(14).std().shift(1)
    dret_prev = dret.shift(1)  # rendimiento de AYER (el de hoy no se conoce todavía)
    vix = yahoo_daily("/tmp/ibex/daily_VIX.csv")["Close"]
    rows = []
    for d in C.index:
        s = sigma.loc[d]
        if s.isna().all() or np.isnan(pc.loc[d]) or np.isnan(vol14.loc[d]):
            continue
        o, p = O.loc[d], pc.loc[d]
        ub = max(o, p) * (1 + band_mult * s.values); lb = min(o, p) * (1 - band_mult * s.values)
        c = C.loc[d].values; vw = vwap.loc[d].values
        vprev = vix[vix.index < d]
        vx = vprev.iloc[-1] if len(vprev) else np.nan
        vx_ch = vprev.iloc[-1] / vprev.iloc[-2] - 1 if len(vprev) > 1 else 0
        pos, n_ent = None, 0
        for i in checks:
            price = c[i]
            if pos:
                sd = pos["side"]
                st = max(ub[i], vw[i]) if sd > 0 else min(lb[i], vw[i])
                if (price - st) * sd < 0:
                    pos["ret"] = sd * ((price - sd * half) - pos["e"]) / pos["e"]
                    rows.append(pos); pos = None
            if pos is None:
                sd = 1 if price > ub[i] else (-1 if price < lb[i] else 0)
                if sd:
                    e = price + sd * half
                    band = ub[i] if sd > 0 else lb[i]
                    first30 = c[5] / o - 1
                    pos = {"date": d, "side": sd, "e": e,
                           "f_side": sd, "f_min": (i + 1) * step, "f_sigma": s.values[i] / vol14.loc[d],
                           "f_beyond": sd * (price / band - 1) / max(s.values[i], 1e-6),
                           "f_gap": (o / p - 1) / vol14.loc[d] * sd, "f_vol14": vol14.loc[d] * 100,
                           "f_ayer": dret_prev.loc[d] / vol14.loc[d] * sd,
                           "f_tend5": (p / C.iloc[:, -1].shift(5).loc[d] - 1) / vol14.loc[d] * sd,
                           "f_vix": vx, "f_vix_ch": vx_ch, "f_vwap": sd * (price / vw[i] - 1) / max(s.values[i], 1e-6),
                           "f_n": n_ent, "f_dow": pd.Timestamp(d).dayofweek,
                           "f_first30": first30 / vol14.loc[d] * sd,
                           "f_move": sd * (price / o - 1) / vol14.loc[d]}
                    n_ent += 1
        if pos:
            pos["ret"] = pos["side"] * ((c[-1] - pos["side"] * half) - pos["e"]) / pos["e"]
            rows.append(pos)
    return pd.DataFrame(rows)


def walk(T, kind="logit", start="2021-01"):
    from research.ibex.wf import make_model
    feats = [c for c in T.columns if c.startswith("f_")]
    X = np.nan_to_num(T[feats].values.astype(float)); y = (T["ret"] > 0).astype(int).values
    month = np.array([str(d)[:7] for d in T["date"]])
    prob = np.full(len(T), np.nan)
    for m in sorted(set(month)):
        if m < start:
            continue
        tr = month < m; te = month == m
        mdl = make_model(kind, C=0.1, min_leaf=60, n=150, leaves=5)
        mdl.fit(X[tr], y[tr]); prob[te] = mdl.predict_proba(X[te])[:, 1]
    return prob


def evaluate(T, prob, thr, lev=3.0):
    """Resultado diario si solo se toman las operaciones con prob ≥ thr (sin prob: se toma)."""
    take = np.isnan(prob) | (prob >= thr)
    T = T.assign(take=take, pnl=1000 * lev * T["ret"] * take)
    daily = T.groupby("date")["pnl"].sum()
    return daily, T


def summary(daily, T, a, b):
    d = daily[(daily.index >= pd.Timestamp(a).date()) & (daily.index < pd.Timestamp(b).date())]
    t = T[(T.date >= pd.Timestamp(a).date()) & (T.date < pd.Timestamp(b).date()) & T["take"]]
    idx = pd.to_datetime(d.index)
    wk = pd.Series(d.values, index=idx).groupby(idx.to_period("W")).sum()
    sh = d.mean() / d.std() * np.sqrt(252) if d.std() > 0 else 0
    return f"{d.sum():8.1f} € sharpe {sh:5.2f} semanas+ {100 * (wk > 0).mean():3.0f}% ops {len(t):4} gan {100 * (t.ret > 0).mean():4.1f}%"


if __name__ == "__main__":
    pts = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
    T = collect(half=pts / 20)
    print("operaciones", len(T), "ganadoras", round(100 * (T.ret > 0).mean(), 1), "%")
    for kind in ("logit", "lgbm"):
        prob = walk(T, kind)
        for thr in (0.0, 0.3, 0.35, 0.4, 0.45):
            daily, TT = evaluate(T, prob, thr)
            print(f"{kind:5} umbral {thr:4}: 2021–23 {summary(daily, TT, '2021-01-01', '2024-01-01')} | "
                  f"2024–26 {summary(daily, TT, '2024-01-01', '2099-01-01')}")
