"""Prueba del torneo: calentamiento corto de todas las versiones + 2 días en vivo con su noche."""
import os, random, shutil, sys, time
from datetime import datetime
sys.path.insert(0, ".")
os.environ.setdefault("SPX_SIM_ROOT", "/tmp/spx-sim-torneo")
os.environ.setdefault("SPX_TORNEO_DIR", "/tmp/spx-sim-torneo/torneo_estado")
shutil.rmtree("/tmp/spx-sim-torneo", ignore_errors=True)
os.makedirs("/tmp/spx-sim-torneo/state"); os.makedirs("/tmp/spx-sim-torneo/docs/data")
from tests import fake
import bot.config as C
C.WARMUP_TRADING_DAYS = 25
import bot.run as R, bot.data as D, bot.torneo as T, bot.mom_run as MR
R.Alpaca = fake.FakeAlpaca
MR.vix_history = fake.fake_vix
R.fx_today = lambda fallback=1.08: 1.05
R.fx_series = lambda a, b, fallback=1.08: {}
T.fx_series = lambda a, b, fallback=1.08: {}
T.MIN_LONG = 10; T.MIN_DAYS_BETWEEN = 0   # para forzar la lógica de cambio en la prueba

def at(y, m, d, hh, mm):
    return int(datetime(y, m, d, hh, mm, tzinfo=D.ET).timestamp())

t0 = time.time()
fake.NOW[0] = at(2026, 12, 6, 20, 0)
T.iniciar(fake.FakeAlpaca(), fake.NOW[0])
print("iniciado en", round(time.time() - t0, 1), "s", sorted(os.listdir(T.DIR)))
rng = random.Random(1)
for day in (7, 8):
    t = at(2026, 12, day, 9, 20)
    while t <= at(2026, 12, day, 16, 20):
        fake.NOW[0] = t; R.tick(); t += 300 + rng.choice([0, 0, 60, 600])
    fake.NOW[0] = at(2026, 12, day, 17, 30)
    R.nightly()
import json
tj = json.load(open("/tmp/spx-sim-torneo/docs/data/torneo.json"))
print("titular:", tj["titular"], "· cambios:", [(c["fecha"], c["de"], c["a"]) for c in tj["cambios"]])
for v in tj["variantes"]:
    print(f"  {v['id']:9s} días={v['n_dias']:3d} r40={v['r40']} total={v['total']} ops={v['ops']}")
s = R.load_state(); print("variante en vivo:", s.get("variant"), "· tiempo total", round(time.time() - t0, 1), "s")
