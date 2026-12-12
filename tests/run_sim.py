"""Prueba completa: calentamiento + 2 días en vivo simulados + aprendizaje nocturno."""
import random, sys, time
from datetime import datetime
sys.path.insert(0, ".")
import os, shutil; os.environ.setdefault("SPX_SIM_ROOT", "/tmp/spx-sim-test")
if os.environ["SPX_SIM_ROOT"].startswith("/tmp/"):  # empezar siempre de cero: con estado previo los resultados cambian
    shutil.rmtree(os.environ["SPX_SIM_ROOT"], ignore_errors=True)
from tests import fake
import bot.run as R
import bot.data as D
R.Alpaca = fake.FakeAlpaca
import bot.mom_run as MR
MR.vix_history = fake.fake_vix
R.fx_today = lambda fallback=1.08: 1.05
R.fx_series = lambda a, b, fallback=1.08: {}

def at(y, m, d, hh, mm):
    return int(datetime(y, m, d, hh, mm, tzinfo=D.ET).timestamp())

t0 = time.time()
rng = random.Random(1)
for day in (7, 8):
    t = at(2026, 12, day, 9, 20)
    end = at(2026, 12, day, 16, 20)
    while t <= end:
        fake.NOW[0] = t
        R.tick()
        t += 300 + rng.choice([0, 0, 0, 60, 240, 600])
    fake.NOW[0] = at(2026, 12, day, 17, 30)
    R.nightly()
print("tiempo total", round(time.time() - t0, 1), "s")
