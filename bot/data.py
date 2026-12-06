"""Acceso a datos: Alpaca (precios SPY, reloj de mercado) y tipo de cambio EUR/USD.

Solo biblioteca estándar: no hace falta instalar nada en GitHub Actions.
"""
import json
import re
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
DATA_URL = "https://data.alpaca.markets/v2"
TRADE_URLS = ["https://paper-api.alpaca.markets/v2", "https://api.alpaca.markets/v2"]


def _get(url, headers=None, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers or {"User-Agent": "spx-sim"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"GET {url.split('?')[0]} falló: {last}")


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    """ISO 8601 con nanosegundos y zona (Z, +hh:mm o -hh:mm) → epoch en segundos."""
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:?\d{2})?$", s.strip())
    if not m:
        raise ValueError(f"Fecha no reconocida: {s}")
    tz = m.group(3) or "Z"
    tz = "+00:00" if tz == "Z" else (tz if ":" in tz else tz[:3] + ":" + tz[3:])
    return int(datetime.fromisoformat(m.group(1) + tz).timestamp())


def et_date(epoch):
    return datetime.fromtimestamp(epoch, ET).date().isoformat()


def et_dt(epoch):
    return datetime.fromtimestamp(epoch, ET)


def rth(bar_t):
    """¿La vela de 5 min empieza dentro de la sesión regular 9:30–16:00 ET?"""
    d = et_dt(bar_t)
    m = d.hour * 60 + d.minute
    return d.weekday() < 5 and 570 <= m < 960


class Alpaca:
    def __init__(self, key=None, secret=None, symbol="SPY"):
        self.key = (key or os.environ.get("ALPACA_KEY_ID", "")).strip()
        self.secret = (secret or os.environ.get("ALPACA_SECRET_KEY", "")).strip()
        if not self.key or not self.secret:
            raise RuntimeError("Faltan ALPACA_KEY_ID / ALPACA_SECRET_KEY (secretos del repositorio)")
        self.symbol = symbol
        self.h = {"APCA-API-KEY-ID": self.key, "APCA-API-SECRET-KEY": self.secret,
                  "User-Agent": "spx-sim"}

    def _trade(self, path):
        """Reloj y calendario: prueba la API de paper trading y, si no, la de cuenta real (solo lectura)."""
        errs = []
        for base in TRADE_URLS:
            try:
                return _get(f"{base}{path}", self.h, retries=2)
            except Exception as e:  # noqa: BLE001
                errs.append(str(e))
        try:
            _get(f"{DATA_URL}/stocks/{self.symbol}/trades/latest?feed=iex", self.h, retries=1)
            data_ok = "la API de datos SÍ acepta las claves"
        except Exception as e:  # noqa: BLE001
            data_ok = f"la API de datos tampoco las acepta ({e})"
        raise RuntimeError(
            "Alpaca rechaza las claves (401). Revisa que ALPACA_KEY_ID sea el 'API Key ID' (empieza por PK "
            "si es de paper trading) y ALPACA_SECRET_KEY el 'Secret Key', sin espacios, y que no se hayan "
            f"regenerado después. Diagnóstico: {data_ok}. Key ID: {len(self.key)} caracteres, empieza por "
            f"'{self.key[:2]}'; Secret: {len(self.secret)} caracteres. Detalle: {errs}")

    def clock(self):
        c = self._trade("/clock")
        return {"now": parse_ts(c["timestamp"]), "is_open": bool(c["is_open"]),
                "next_open": parse_ts(c["next_open"]), "next_close": parse_ts(c["next_close"])}

    def calendar(self, start, end):
        q = urllib.parse.urlencode({"start": start, "end": end})
        out = {}
        for d in self._trade(f"/calendar?{q}"):
            close_h, close_m = map(int, d["close"].split(":"))
            dd = datetime.fromisoformat(d["date"]).replace(hour=close_h, minute=close_m, tzinfo=ET)
            out[d["date"]] = int(dd.timestamp())
        return out  # fecha -> epoch del cierre

    def bars(self, start_dt, end_dt, timeframe="5Min"):
        """Velas de 5 min (feed IEX, gratuito y en tiempo real)."""
        out, token = [], None
        while True:
            p = {"timeframe": timeframe, "start": iso(start_dt), "end": iso(end_dt),
                 "feed": "iex", "limit": 10000, "adjustment": "raw", "sort": "asc"}
            if token:
                p["page_token"] = token
            r = _get(f"{DATA_URL}/stocks/{self.symbol}/bars?{urllib.parse.urlencode(p)}", self.h)
            for b in r.get("bars") or []:
                out.append({"t": parse_ts(b["t"]), "o": float(b["o"]), "h": float(b["h"]),
                            "l": float(b["l"]), "c": float(b["c"]), "v": float(b.get("v", 0))})
            token = r.get("next_page_token")
            if not token:
                break
        return [b for b in out if rth(b["t"])]

    def last_price(self):
        r = _get(f"{DATA_URL}/stocks/{self.symbol}/trades/latest?feed=iex", self.h)
        tr = r["trade"]
        return float(tr["p"]), parse_ts(tr["t"])


# ---------------- Tipo de cambio (BCE vía Frankfurter, sin clave) ----------------
FX_HOSTS = ["https://api.frankfurter.dev/v1", "https://api.frankfurter.app"]


def fx_today(fallback=1.08):
    for h in FX_HOSTS:
        try:
            return float(_get(f"{h}/latest?from=EUR&to=USD", retries=2)["rates"]["USD"])
        except Exception:  # noqa: BLE001
            continue
    return fallback


def fx_series(start, end, fallback=1.08):
    for h in FX_HOSTS:
        try:
            r = _get(f"{h}/{start}..{end}?from=EUR&to=USD", retries=2)
            return {d: float(v["USD"]) for d, v in r["rates"].items()}
        except Exception:  # noqa: BLE001
            continue
    return {}


def fx_for(series, day, fallback=1.08):
    keys = sorted(k for k in series if k <= day)
    return series[keys[-1]] if keys else fallback


def aggregate_daily(bars):
    """Velas diarias de la sesión regular construidas a partir de las de 5 min."""
    days = {}
    for b in bars:
        d = et_date(b["t"])
        x = days.get(d)
        if x is None:
            days[d] = {"date": d, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"]}
        else:
            x["h"] = max(x["h"], b["h"]); x["l"] = min(x["l"], b["l"])
            x["c"] = b["c"]; x["v"] += b["v"]
    return [days[k] for k in sorted(days)]


def group_by_day(bars):
    g = {}
    for b in bars:
        g.setdefault(et_date(b["t"]), []).append(b)
    return g


def default_close(day_bars):
    """Hora de cierre (epoch) deducida de las velas: 16:00 ET, o antes si fue sesión corta."""
    d = et_dt(day_bars[0]["t"])
    close16 = int(d.replace(hour=16, minute=0, second=0, microsecond=0).timestamp())
    last_end = day_bars[-1]["t"] + 300
    if last_end < close16 - 3600:  # día de cierre anticipado (p.ej. 13:00)
        d13 = int(d.replace(hour=13, minute=0, second=0, microsecond=0).timestamp())
        return max(last_end, d13)
    return close16


def day_open_ts(day_str):
    d = datetime.fromisoformat(day_str).replace(hour=9, minute=30, tzinfo=ET)
    return int(d.timestamp())


def days_ago(n):
    return datetime.now(timezone.utc) - timedelta(days=n)


__all__ = ["Alpaca", "ET", "et_date", "et_dt", "fx_today", "fx_series", "fx_for",
           "aggregate_daily", "group_by_day", "default_close", "day_open_ts", "days_ago", "date"]


# ---------------- VIX (cierre diario) ----------------
def vix_history():
    """{AAAA-MM-DD: cierre}. Fuente oficial CBOE; si falla, Yahoo."""
    import csv, io
    try:
        req = urllib.request.Request("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv",
                                     headers={"User-Agent": "Mozilla/5.0 spx-sim"})
        with urllib.request.urlopen(req, timeout=30) as r:
            txt = r.read().decode()
        out = {}
        for row in csv.DictReader(io.StringIO(txt)):
            d = row.get("DATE") or row.get("Date")
            if not d:
                continue
            if "/" in d:
                m, dd, y = d.split("/")
                d = f"{y}-{int(m):02d}-{int(dd):02d}"
            out[d] = float(row.get("CLOSE") or row.get("Close"))
        if out:
            return out
    except Exception:  # noqa: BLE001
        pass
    r = _get("https://query1.finance.yahoo.com/v8/finance/chart/%5EVIX?range=10y&interval=1d",
             {"User-Agent": "Mozilla/5.0"})
    res = r["chart"]["result"][0]
    closes = res["indicators"]["quote"][0]["close"]
    return {datetime.fromtimestamp(t, ET).date().isoformat(): float(c)
            for t, c in zip(res["timestamp"], closes) if c is not None}
