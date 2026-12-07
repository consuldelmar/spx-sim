"""Cartera de tendencia diaria en varios activos (estilo fondos de futuros), comparada con el SPY.

Uso: python3 -m research.trend carpeta_csv [mom_daily.json]
  carpeta_csv: CSV diarios de Yahoo (research-yahoo.yml). mom_daily.json: {fecha: ret_pct} del modo momentum.

Señal (fin de mes): media de los signos de la rentabilidad a 1, 3 y 12 meses.
A) Solo compras: cada activo en tendencia alcista pesa ∝ 1/volatilidad; el resto, en liquidez (BIL). Sin apalancamiento.
B) Compras y ventas con objetivo de volatilidad del 10 % (apalancamiento ≤ 3x, recargo de financiación de CFD).
Se ejecuta con un día de retraso; coste 0,05 % por unidad de rotación.
"""
import json
import sys

import numpy as np
import pandas as pd

RISKY = ["SPY", "EFA", "EEM", "EWJ", "EZU", "IWM", "TLT", "IEF", "GLD", "SLV", "DBC", "UUP", "VNQ"]
COST = 0.0005
FIN = 0.02  # recargo anual de financiación de CFD sobre el nominal (variante B)


def load(folder, t):
    df = pd.read_csv(f"{folder}/{t}.csv", header=0, skiprows=[1, 2]).rename(columns={"Price": "date"})
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")["Adj Close"].astype(float).dropna()


def metrics(r, cash):
    r = r.dropna()
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    vol = r.std() * np.sqrt(252)
    ex = (r - cash.reindex(r.index).fillna(0))
    sharpe = ex.mean() / r.std() * np.sqrt(252) if r.std() > 0 else 0
    dd = (1 - eq / eq.cummax()).max()
    by = (1 + r).groupby(r.index.year).prod() - 1
    return {"x1000": round(1000 * eq.iloc[-1]), "anual_pct": round(100 * cagr, 1), "vol_pct": round(100 * vol, 1),
            "sharpe": round(sharpe, 2), "caida_pct": round(100 * dd, 1), "peor_año_pct": round(100 * by.min(), 1),
            "años_pos": f"{int((by > 0).sum())}/{len(by)}", "por_año": {int(k): round(100 * v, 1) for k, v in by.items()}}


def main():
    folder = sys.argv[1]
    px = pd.concat({t: load(folder, t) for t in RISKY + ["BIL"]}, axis=1).sort_index()
    px = px[px.index >= "2007-06-01"].ffill(limit=5)
    r = px.pct_change().fillna(0)
    cash = r["BIL"]
    R = r[RISKY]
    vol = R.rolling(60).std() * np.sqrt(252)
    me = px.groupby([px.index.year, px.index.month]).tail(1).index  # cierres de fin de mes
    sig = sum(np.sign(px[RISKY].loc[me] / px[RISKY].shift(n).loc[me] - 1) for n in (21, 63, 252)) / 3
    sig = sig.where(px[RISKY].shift(252).loc[me].notna())

    # A) solo compras, sin apalancamiento
    iv = (1 / vol.loc[me]).where(sig.notna())
    wA = (sig.clip(lower=0) * iv).div(iv.sum(axis=1), axis=0).fillna(0)
    # B) compras y ventas, objetivo de volatilidad 10 %
    raw = (sig * (1 / vol.loc[me])).fillna(0)
    wB = []
    for d in me:
        w = raw.loc[d]
        win = R.loc[:d].tail(60)
        if len(win) < 60 or (w != 0).sum() == 0:
            wB.append(w * 0); continue
        pv = np.sqrt(w @ win.cov().values @ w * 252)
        k = 0.10 / pv if pv > 0 else 0
        w = w * k
        g = w.abs().sum()
        wB.append(w * (3 / g) if g > 3 else w)
    wB = pd.DataFrame(wB, index=me)

    out = {}
    start = "2010-01-01"

    def run(W, kind):
        Wd = W.reindex(r.index).ffill().shift(2).fillna(0)  # decide al cierre de fin de mes, opera al día siguiente
        turn = Wd.diff().abs().sum(axis=1).fillna(0)
        if kind == "A":
            ret = (Wd * R).sum(axis=1) + (1 - Wd.sum(axis=1)) * cash - COST * turn
        else:
            ret = (Wd * R.sub(cash, axis=0)).sum(axis=1) + cash - FIN / 252 * Wd.abs().sum(axis=1) - COST * turn
        return ret[ret.index >= start], Wd

    rA, WdA = run(wA, "A")
    rB, WdB = run(wB, "B")
    spy = R["SPY"][R.index >= start]
    sixty = (0.6 * R["SPY"] + 0.4 * R["IEF"])[R.index >= start]
    series = {"SPY (comprar y mantener)": spy, "60 % SPY / 40 % bonos": sixty,
              "Tendencia A (solo compras)": rA, "Tendencia B (compras y ventas, 10 % vol)": rB}
    if len(sys.argv) > 2:
        md = json.load(open(sys.argv[2]))
        mom = pd.Series({pd.Timestamp(k): v / 100 for k, v in md.items()}).reindex(r.index).fillna(0)
        series["Momentum 5x"] = mom
        for nm, base in (("SPY", spy), ("Tendencia A", rA)):
            series[f"50 % {nm} + 50 % momentum 5x"] = 0.5 * base + 0.5 * mom  # rebalanceo diario aproximado
    res = {"desde": start, "hasta": str(r.index[-1].date()), "completo": {}, "2010-2020": {}, "2021-hoy": {}}
    for k, s in series.items():
        if "omentum" not in k:
            res["completo"][k] = metrics(s, cash)
            res["2010-2020"][k] = metrics(s[s.index < "2021-01-01"], cash)
        res["2021-hoy"][k] = metrics(s[s.index >= "2021-01-01"], cash)
    res["corr_con_SPY"] = {k: round(float(np.corrcoef(s[s.index >= "2021-01-01"], spy[spy.index >= "2021-01-01"])[0, 1]), 2)
                           for k, s in series.items() if k != "SPY (comprar y mantener)"}
    res["exposicion_media_A"] = round(float(WdA[WdA.index >= start].sum(axis=1).mean()), 2)
    res["apalancamiento_medio_B"] = round(float(WdB[WdB.index >= start].abs().sum(axis=1).mean()), 2)
    last = WdA.iloc[-1]
    res["cartera_A_hoy"] = {k: round(100 * v, 1) for k, v in last[last > 0.001].sort_values(ascending=False).items()}
    json.dump(res, open("/tmp/trend_res.json", "w"), ensure_ascii=False, indent=1)
    for per in ("completo", "2010-2020", "2021-hoy"):
        print(f"\n== {per}")
        for k, m in res[per].items():
            print(f"{k:42s} x1000={m['x1000']:>6} anual={m['anual_pct']:>5}% vol={m['vol_pct']:>5}% sharpe={m['sharpe']:>5} "
                  f"caída={m['caida_pct']:>5}% peor_año={m['peor_año_pct']:>6}% años+={m['años_pos']}")
    print("\ncorrelación con SPY (2021-hoy):", res["corr_con_SPY"])
    print("exposición media A:", res["exposicion_media_A"], "· apalancamiento medio B:", res["apalancamiento_medio_B"])
    print("cartera A hoy (%):", res["cartera_A_hoy"])
    print("por año A:", res["completo"]["Tendencia A (solo compras)"]["por_año"])
    print("por año SPY:", res["completo"]["SPY (comprar y mantener)"]["por_año"])
    print("por año B:", res["completo"]["Tendencia B (compras y ventas, 10 % vol)"]["por_año"])


if __name__ == "__main__":
    main()
