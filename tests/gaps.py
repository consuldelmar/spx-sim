"""Ejecuciones perdidas: el día se corta a las 13:00 y lo liquida el proceso nocturno; un día entero sin ejecuciones."""
import sys, json
from datetime import datetime
sys.path.insert(0, ".")
import os, shutil; os.environ["SPX_SIM_ROOT"] = "/tmp/spx-sim-gaps"
shutil.rmtree("/tmp/spx-sim-gaps", ignore_errors=True)  # empezar siempre de cero: con estado previo los resultados cambian
from tests import fake
import bot.run as R, bot.data as D
R.Alpaca = fake.FakeAlpaca
import bot.mom_run as MR
MR.vix_history = fake.fake_vix
R.fx_today = lambda fallback=1.08: 1.05
R.fx_series = lambda a, b, fallback=1.08: {}
at = lambda d, h, m: int(datetime(2026, 12, d, h, m, tzinfo=D.ET).timestamp())
t = at(7, 9, 31)
while t <= at(7, 13, 0):
    fake.NOW[0] = t; R.tick(); t += 900
fake.NOW[0] = at(7, 17, 40); R.nightly()
for hm in [(10, 0), (11, 30), (15, 55)]:
    fake.NOW[0] = at(9, *hm); R.tick()
fake.NOW[0] = at(9, 16, 5); R.tick()
fake.NOW[0] = at(9, 17, 40); R.nightly()
days = json.load(open("/tmp/spx-sim-gaps/docs/data/days.json"))
for d in days: print(d["date"], d["pnl_eur"], d["n_trades"])
