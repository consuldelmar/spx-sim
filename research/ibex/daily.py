"""Conjunto de datos diario del IBEX: lo que se sabe antes/al abrir y lo que pasa después.

Una fila por sesión. Variables conocidas a las 9:00 (o a la hora de entrada) y objetivos.
"""
import numpy as np
import pandas as pd

from research.ibex.load import dk, yahoo_daily, MAD

D = "/tmp/ibex/"


def price_at(series_loc, when):
    """Último cierre de vela que termina como muy tarde en `when` (índice = inicio de vela)."""
    return series_loc


def build(entry="09:00"):
    esp = dk(D + "dk/espidxeur_m5.csv").tz_convert(MAD)
    usa = dk(D + "dk/usa500idxusd_m5.csv").tz_convert(MAD)
    deu = dk(D + "dk/deuidxeur_m5.csv").tz_convert(MAD)
    jpn = dk(D + "dk/jpnidxjpy_h1.csv").tz_convert(MAD)
    hkg = dk(D + "dk/hkgidxhkd_h1.csv").tz_convert(MAD)
    ks = yahoo_daily(D + "daily_KS11.csv")
    n225 = yahoo_daily(D + "daily_N225.csv")
    vix = yahoo_daily(D + "daily_VIX.csv")
    gspc = yahoo_daily(D + "daily_GSPC.csv")

    # precio al cierre de cada vela, indexado por fin de vela
    def end_index(df, minutes):
        s = df["close"].copy()
        s.index = s.index + pd.Timedelta(minutes=minutes)
        return s
    esp_c = end_index(esp, 5); usa_c = end_index(usa, 5); deu_c = end_index(deu, 5)
    jpn_c = end_index(jpn, 60); hkg_c = end_index(hkg, 60)

    def asof(s, t):
        i = s.index.searchsorted(t, side="right") - 1
        return s.iloc[i] if i >= 0 else np.nan

    t_esp = esp.index.strftime("%H:%M")
    sess = esp[(t_esp >= "09:00") & (t_esp <= "17:25")]
    days = sorted(set(sess.index.date))
    by = {d: g for d, g in sess.groupby(sess.index.date)}
    rows = []
    prev = None
    hist = []  # (o,h,l,c) de sesiones anteriores
    for d in days:
        g = by[d]
        if len(g) < 95:
            prev = None
            continue
        o, c = g["open"].iloc[0], g["close"].iloc[-1]
        hi, lo = g["high"].max(), g["low"].min()
        tz = g.index.tz
        t900 = pd.Timestamp(f"{d} 09:00", tz=tz)
        t_entry = pd.Timestamp(f"{d} {entry}", tz=tz)
        if prev is not None and len(hist) >= 21:
            pc, pdate = prev
            t_pc = pd.Timestamp(f"{pdate} 17:30", tz=tz)
            t_us_close = pd.Timestamp(f"{pdate} 22:00", tz=tz)
            t_855 = pd.Timestamp(f"{d} 08:55", tz=tz)
            t_800 = pd.Timestamp(f"{d} 08:00", tz=tz)
            H = pd.DataFrame(hist[-21:], columns=["o", "h", "l", "c"])
            trs = np.maximum(H.h - H.l, np.maximum(abs(H.h - H.c.shift()), abs(H.l - H.c.shift())))[1:]
            atrd = trs.mean() / pc  # en % del precio
            e_entry = asof(esp_c, t_entry) if entry != "09:00" else o
            r = {
                "date": d, "o": o, "c": c, "hi": hi, "lo": lo, "pc": pc, "atrd": atrd, "entry": e_entry,
                "gap": (o / pc - 1) / atrd,
                "pre_ibex": (asof(esp_c, t_855) / pc - 1) / atrd,
                "us_tarde": (asof(usa_c, t_us_close) / asof(usa_c, t_pc) - 1) / atrd,
                "us_noche": (asof(usa_c, t_855) / asof(usa_c, t_us_close) - 1) / atrd,
                "us_total": (asof(usa_c, t_855) / asof(usa_c, t_pc) - 1) / atrd,
                "dax_noche": (asof(deu_c, t_855) / asof(deu_c, t_pc) - 1) / atrd,
                "jpn_noche": (asof(jpn_c, t_800) / asof(jpn_c, t_pc) - 1) / atrd,
                "hkg_noche": (asof(hkg_c, t_800) / asof(hkg_c, t_pc) - 1) / atrd,
                "ret_ayer": (pc / hist[-2][3] - 1) / atrd,
                "tend5": (pc / hist[-6][3] - 1) / atrd,
                "tend20": (pc / hist[-21][3] - 1) / atrd,
                "pos_ayer": 2 * (pc - hist[-1][2]) / max(hist[-1][1] - hist[-1][2], 1e-9) - 1,
                "rango_ayer": (hist[-1][1] - hist[-1][2]) / pc / atrd,
                "atrd_rel": atrd / (np.mean([abs(hist[-k][3] / hist[-k - 1][3] - 1) for k in range(1, 21)]) + 1e-9),
                "dow": pd.Timestamp(d).dayofweek,
                "mes_fin": int(pd.Timestamp(d).is_month_end or (pd.Timestamp(d) + pd.offsets.BDay(1)).month != pd.Timestamp(d).month),
            }
            for name, ser in (("kospi", ks), ("nikkei", n225)):
                if d in ser.index:
                    row = ser.loc[d]
                    pos = ser.index.get_loc(d)
                    prevc = ser["Close"].iloc[pos - 1] if pos > 0 else np.nan
                    r[f"{name}_dia"] = (row["Close"] / prevc - 1) / atrd
                    r[f"{name}_intradia"] = (row["Close"] / row["Open"] - 1) / atrd
                else:
                    r[f"{name}_dia"] = np.nan; r[f"{name}_intradia"] = np.nan
            vprev = vix[vix.index < d]
            r["vix"] = vprev["Close"].iloc[-1] if len(vprev) else np.nan
            r["vix_cambio"] = (vprev["Close"].iloc[-1] / vprev["Close"].iloc[-2] - 1) if len(vprev) > 1 else np.nan
            gp = gspc[gspc.index < d]
            r["sp_ayer"] = (gp["Close"].iloc[-1] / gp["Close"].iloc[-2] - 1) / atrd if len(gp) > 1 else np.nan
            # objetivos
            r["y_oc"] = c / e_entry - 1
            r["y_up"] = int(c > e_entry)
            rows.append(r)
        hist.append((o, hi, lo, c))
        prev = (c, d)
    return pd.DataFrame(rows).set_index("date"), by


FEATS = ["gap", "pre_ibex", "us_tarde", "us_noche", "us_total", "dax_noche", "jpn_noche", "hkg_noche",
         "ret_ayer", "tend5", "tend20", "pos_ayer", "rango_ayer", "atrd_rel", "dow", "mes_fin",
         "kospi_dia", "kospi_intradia", "nikkei_dia", "nikkei_intradia", "vix", "vix_cambio", "sp_ayer"]
