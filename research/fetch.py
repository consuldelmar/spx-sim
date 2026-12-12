"""Descarga velas de 5 min (o de TIMEFRAME, p. ej. 1Min) de la sesión regular para investigación.

Uso: python3 -m research.fetch 2025-06-01            → bars.json.gz (SPY)
     python3 -m research.fetch 2020-07-01 DIA,IWM    → bars_DIA.json.gz, bars_IWM.json.gz (ajustadas por splits)
"""
import gzip
import json
import os
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone

from bot.data import Alpaca, ET, DATA_URL, _get, iso, parse_ts, rth


FEED = os.environ.get("FEED", "iex")  # FEED=sip → todo el mercado (gratis si tiene más de 15 min)
TF = os.environ.get("TIMEFRAME") or "5Min"  # TIMEFRAME=1Min → velas de 1 min (bars_1Min.json.gz)


def bars(c, symbol, start_dt, end_dt, adjustment):
    out, token = [], None
    while True:
        p = {"timeframe": TF, "start": iso(start_dt), "end": iso(end_dt), "feed": FEED,
             "limit": 10000, "adjustment": adjustment, "sort": "asc"}
        if token:
            p["page_token"] = token
        r = _get(f"{DATA_URL}/stocks/{symbol}/bars?{urllib.parse.urlencode(p)}", c.h)
        for b in r.get("bars") or []:
            out.append([parse_ts(b["t"]), float(b["o"]), float(b["h"]), float(b["l"]), float(b["c"]),
                        float(b.get("v", 0))])
        token = r.get("next_page_token")
        if not token:
            break
    return [b for b in out if rth(b[0])]


day0 = sys.argv[1] if len(sys.argv) > 1 else "2025-06-01"
start = datetime.fromisoformat(day0).replace(tzinfo=ET)
end = datetime.now(timezone.utc) - timedelta(minutes=20)
c = Alpaca()
cal = c.calendar(day0, datetime.now(ET).date().isoformat())
if len(sys.argv) > 2:
    for sym in sys.argv[2].split(","):
        try:
            bb = bars(c, sym, start, end, "split")
        except Exception as e:  # noqa: BLE001
            print("FALLO", sym, e); continue
        with gzip.open(f"bars_{sym}.json.gz", "wt") as f:
            json.dump({"bars": bb, "close": cal}, f)
        print(sym, "velas", len(bb))
else:
    bb = bars(c, "SPY", start, end, "raw")
    name = "bars" + ("" if FEED == "iex" else f"_{FEED}") + ("" if TF == "5Min" else f"_{TF}")
    with gzip.open(name + ".json.gz", "wt") as f:
        json.dump({"bars": bb, "close": cal}, f)
    print("velas", len(bb), "días calendario", len(cal))
