import sys
from datetime import datetime
sys.path.insert(0, ".")
import os; os.environ.setdefault("SPX_SIM_ROOT", "/tmp/spx-sim-test")
from tests import fake
import bot.run as R, bot.data as D
R.Alpaca = fake.FakeAlpaca
import bot.mom_run as MR
MR.vix_history = fake.fake_vix
R.fx_today = lambda fallback=1.08: 1.05
at=lambda d,h,m:int(datetime(2026,12,d,h,m,tzinfo=D.ET).timestamp())
t=at(9,9,35)
while t<=at(9,13,2):
    fake.NOW[0]=t; R.tick(); t+=300
