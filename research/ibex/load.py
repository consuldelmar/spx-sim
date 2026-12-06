"""Carga de datos para la investigación del IBEX (Dukascopy + Yahoo)."""
import pandas as pd

MAD = "Europe/Madrid"


def dk(path):
    df = pd.read_csv(path)
    df["ts"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df = df.set_index("ts").drop(columns=["timestamp"])
    return df[df["close"] > 0]


def yahoo_daily(path):
    df = pd.read_csv(path, header=0, skiprows=[1, 2])
    df = df.rename(columns={"Price": "date"})
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df.set_index("date")[["Open", "High", "Low", "Close"]].astype(float).dropna()


def session(esp, start="09:00", end="17:25"):
    """Velas de la sesión regular del IBEX (hora de Madrid)."""
    loc = esp.tz_convert(MAD)
    t = loc.index.strftime("%H:%M")
    s = loc[(t >= start) & (t <= end)].copy()
    s["date"] = s.index.date
    return s
