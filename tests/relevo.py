"""Relevo de las 15:40: si la intradía y la reversión de cierre van en el mismo sentido, no se cierra y reabre."""
import sys
sys.path.insert(0, ".")
import bot.engine as E
from bot import config as C

H = C.HALF_SPREAD_SPY
OPEN_T, CLOSE_T = 1_797_000_000, 1_797_000_000 + 390 * 60
T1540 = CLOSE_T - 20 * 60


def day(side_intradia, price_1540, eod_hist=None):
    st = E.new_state()
    if eod_hist is not None:
        st["eod_hist"] = eod_hist
    eng = E.Engine(st)
    eng.start_day("2026-12-11", 1.0, OPEN_T, CLOSE_T)
    d = eng.day
    d["bars"] = [[OPEN_T, 700.0, 701.0, 699.0, 700.5]]           # apertura del día: 700
    tr = d["trader"]
    E._open(tr, side_intradia, 702.0, OPEN_T + 3600, 1.0, eng.P, 0.4, [], "intradia")
    eng._maybe_handover(price_1540, T1540, 0.4)
    E.decide(tr, price_1540, T1540, 0.4, 1.0, eng.P, False, True, [])   # must_flat a las 15:40
    eng._end_of_day_reversal(price_1540, T1540, 0.4, 1.0)
    if tr["pos"]:
        E._close(tr, 699.0, CLOSE_T, "cierre_dia", eng.P)
    return tr, d


# 1) corto intradía y el SPY por encima de la apertura → la de cierre también va corta: relevo
tr, d = day(-1, 701.0)
r = [t["reason"] for t in tr["trades"]]
assert r == ["relevo_cierre", "cierre_dia"], r
assert [t["strategy"] for t in tr["trades"]] == ["intradia", "cierre"]
qty = tr["trades"][0]["qty"]
esperado = 1000.0 + qty * ((702.0 - H) - (699.0 + H))        # un solo spread en total
assert abs(tr["cash"] - esperado) < 1e-6, (tr["cash"], esperado)
assert d["eod"]["side"] == -1 and d["eod"]["active"]
print("relevo mismo sentido: ok · ahorro frente a cerrar y reabrir ≈", round(2 * H * qty, 3), "$")

# 2) corto intradía y el SPY por debajo de la apertura → la de cierre va larga: se cierra y se abre (sin relevo)
tr, d = day(-1, 699.5)
r = [(t["reason"], t["strategy"], t["side"]) for t in tr["trades"]]
assert r == [("cierre_dia", "intradia", "short"), ("cierre_dia", "cierre", "long")], r
print("sentido contrario: ok")

# 3) reversión de cierre desactivada (sus últimos 40 días en la sombra suman negativo) → solo se cierra la intradía
tr, d = day(-1, 701.0, eod_hist=[["2026-11-%02d" % (i % 28 + 1), -0.1] for i in range(40)])
r = [t["reason"] for t in tr["trades"]]
assert r == ["cierre_dia"], r
print("reversión inactiva: ok")
print("todo ok")
