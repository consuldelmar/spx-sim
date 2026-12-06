"""Alpaca falso con datos sintéticos deterministas (solo para pruebas locales)."""
import math, random
from datetime import datetime, timedelta
from bot.data import ET

NOW = [0]

def _bars_for_day(d):
    rng = random.Random(d.toordinal())
    base = 600 * math.exp(0.0003 * (d.toordinal() - 739000))
    rng2 = random.Random(d.toordinal() - 1)
    prev_close = base * (1 + rng2.gauss(0, 0.004))
    px = prev_close * (1 + rng.gauss(0, 0.003))
    mu = rng.gauss(0, 0.0002)
    prev = 0.0
    out = []
    t0 = datetime(d.year, d.month, d.day, 9, 30, tzinfo=ET)
    for k in range(78):
        r = mu + 0.15 * prev + rng.gauss(0, 0.0008)
        o = px; c = px * (1 + r)
        h = max(o, c) * (1 + abs(rng.gauss(0, 0.0003))); l = min(o, c) * (1 - abs(rng.gauss(0, 0.0003)))
        out.append({"t": int((t0 + timedelta(minutes=5 * k)).timestamp()), "o": o, "h": h, "l": l, "c": c,
                    "v": rng.uniform(5e4, 2e5)})
        px = c; prev = r
    return out

class FakeAlpaca:
    def __init__(self, *a, **k): pass
    def clock(self):
        n = NOW[0]; d = datetime.fromtimestamp(n, ET)
        o = d.replace(hour=9, minute=30, second=0, microsecond=0); c = d.replace(hour=16, minute=0, second=0, microsecond=0)
        is_open = d.weekday() < 5 and o <= d < c
        nc = c if d < c else c + timedelta(days=1)
        return {"now": n, "is_open": is_open, "next_open": int(o.timestamp()), "next_close": int(nc.timestamp())}
    def calendar(self, start, end):
        out = {}
        d = datetime.fromisoformat(start).date(); e = datetime.fromisoformat(end).date()
        while d <= e:
            if d.weekday() < 5:
                out[d.isoformat()] = int(datetime(d.year, d.month, d.day, 16, tzinfo=ET).timestamp())
            d += timedelta(days=1)
        return out
    def bars(self, start_dt, end_dt, timeframe="5Min"):
        s, e = int(start_dt.timestamp()), int(end_dt.timestamp())
        d = start_dt.astimezone(ET).date(); out = []
        while d <= end_dt.astimezone(ET).date():
            if d.weekday() < 5:
                out += [b for b in _bars_for_day(d) if s <= b["t"] < e]
            d += timedelta(days=1)
        return out
    def last_price(self):
        n = NOW[0]
        bs = self.bars(datetime.fromtimestamp(n - 86400, ET), datetime.fromtimestamp(n, ET))
        b = [x for x in bs if x["t"] <= n]
        return (b[-1]["o"] if b else 600.0), n


def fake_vix():
    from datetime import date, timedelta
    out, d = {}, date(2020, 1, 1)
    while d <= date(2027, 1, 1):
        out[d.isoformat()] = 18.0 + (d.toordinal() % 7)
        d += timedelta(days=1)
    return out
