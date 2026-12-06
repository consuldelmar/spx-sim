"""Descarga velas de 5 min de SPY (sesión regular) para investigación. Uso: python3 -m research.fetch 2025-06-01"""
import json, sys, gzip
from datetime import datetime, timezone
from bot.data import Alpaca, ET

start = datetime.fromisoformat(sys.argv[1] if len(sys.argv) > 1 else "2025-06-01").replace(tzinfo=ET)
c = Alpaca()
bars = c.bars(start, datetime.now(timezone.utc))
cal = c.calendar(sys.argv[1] if len(sys.argv) > 1 else "2025-06-01", datetime.now(ET).date().isoformat())
with gzip.open("bars.json.gz", "wt") as f:
    json.dump({"bars": [[b["t"], b["o"], b["h"], b["l"], b["c"], b["v"]] for b in bars], "close": cal}, f)
print("velas", len(bars), "días calendario", len(cal))
