"""¿Hay patrones del SPY que se cumplan el 60-70 % y que además ganen tras costes?  Uso: python3 -m research.patrones60 bars6y.json.gz"""
import gzip, json, random, sys
from collections import defaultdict
SRC = sys.argv[1] if len(sys.argv) > 1 else "/tmp/rdata/bars6y.json.gz"
from bot.data import et_date, et_dt

raw = json.load(gzip.open(SRC, "rt"))
days = defaultdict(list)
for t, o, h, l, c, v in raw["bars"]:
    days[et_date(t)].append((t, o, h, l, c))
D = sorted(days)
COST = 0.10  # $ ida y vuelta (1 punto de spread del CFD)
LEV = 3.0


def mins(t):
    d = et_dt(t); return d.hour * 60 + d.minute


def report(name, trades):
    """trades: lista de (fecha, rendimiento bruto en % sin apalancar, precio)"""
    if not trades:
        print(name, "sin operaciones"); return
    net = [r - 100 * COST / px for _, r, px in trades]
    hit = sum(1 for r in net if r > 0) / len(net)
    wins = [r for r in net if r > 0]; loss = [r for r in net if r <= 0]
    eur = sum(net) * LEV * 10  # 1.000 €/día, 3x
    yrs = defaultdict(float)
    for (d, _, _), r in zip(trades, net):
        yrs[d[:4]] += r * LEV * 10
    pos_years = sum(1 for v in yrs.values() if v > 0)
    print(f"{name}: n={len(net)} acierto={100*hit:.0f}% gana_media={sum(wins)/max(1,len(wins)):.2f}% "
          f"pierde_media={sum(loss)/max(1,len(loss)):.2f}% total3x={eur:+.0f}€ años+={pos_years}/{len(yrs)}")


# 1) Cierre del hueco (gap fill): abrir contra el hueco, objetivo = cierre de ayer
for lo, hi in [(0.1, 0.3), (0.1, 0.5), (0.5, 1.0)]:
    fills, n = 0, 0
    tr_nostop, tr_stop = [], []
    for i in range(1, len(D)):
        y, d = days[D[i - 1]], days[D[i]]
        pc, op = y[-1][4], d[0][1]
        g = 100 * (op / pc - 1)
        if not lo <= abs(g) < hi:
            continue
        n += 1
        side = -1 if g > 0 else 1
        dist = abs(op - pc)
        filled, stopped = False, False
        res_ns = None; res_s = None
        for t, o, h, l, c in d:
            hit_tp = (l <= pc) if side < 0 else (h >= pc)
            hit_sl = (h >= op + dist) if side < 0 else (l <= op - dist)
            if res_s is None and hit_sl:
                res_s = -100 * dist / op  # peor caso: stop antes que objetivo en la misma vela
            if hit_tp:
                if res_ns is None:
                    res_ns = 100 * dist / op; filled = True
                if res_s is None:
                    res_s = 100 * dist / op
            if res_ns is not None and res_s is not None:
                break
        last = d[-1][4]
        eod = 100 * side * (last - op) / op
        tr_nostop.append((D[i], res_ns if res_ns is not None else eod, op))
        tr_stop.append((D[i], res_s if res_s is not None else eod, op))
        fills += filled
    print(f"\nHueco {lo}-{hi}%: {n} días, se cierra el {100*fills/n:.0f}%")
    report("  sin stop (sale al cierre si no se cumple)", tr_nostop)
    report("  con stop 1:1", tr_stop)

# 2) La trampa del % de acierto: objetivo pequeño y stop grande, dirección al azar
rng = random.Random(1)
for tp, sl in [(0.2, 1.0), (0.3, 1.5)]:
    tr = []
    for d0 in D:
        d = [b for b in days[d0] if mins(b[0]) >= 600]
        if not d:
            continue
        side = rng.choice((1, -1)); px = d[0][1]; res = None
        for t, o, h, l, c in d:
            up, dn = 100 * (h / px - 1), 100 * (l / px - 1)
            if (side > 0 and dn <= -sl) or (side < 0 and up >= sl):
                res = -sl; break
            if (side > 0 and up >= tp) or (side < 0 and dn <= -tp):
                res = tp; break
        if res is None:
            res = 100 * side * (d[-1][4] / px - 1)
        tr.append((d0, res, px))
    report(f"\nAzar con objetivo {tp}% y stop {sl}%", tr)

# 3) Dirección del día (apertura → cierre)
oc = {d: 100 * (days[d][-1][4] / days[d][0][1] - 1) for d in D}
cc = {D[i]: 100 * (days[D[i]][-1][4] / days[D[i - 1]][-1][4] - 1) for i in range(1, len(D))}
up = sum(1 for d in D if oc[d] > 0) / len(D)
print(f"\nDías con cierre > apertura: {100*up:.0f}%")
for name, cond in [("tras día bajista", lambda i: cc[D[i - 1]] < 0),
                   ("tras caída >1%", lambda i: cc[D[i - 1]] < -1),
                   ("tras 3 días bajistas", lambda i: all(cc[D[i - k]] < 0 for k in (1, 2, 3))),
                   ("tras subida >1%", lambda i: cc[D[i - 1]] > 1)]:
    idx = [i for i in range(4, len(D)) if cond(i)]
    tr = [(D[i], oc[D[i]], days[D[i]][0][1]) for i in idx]
    report(f"  largo de apertura a cierre {name}", tr)

# 4) Primera media hora → última media hora (Gao et al. 2018)
tr = []
for i in range(1, len(D)):
    d = days[D[i]]; pc = days[D[i - 1]][-1][4]
    b10 = [b for b in d if mins(b[0]) == 595]; b1530 = [b for b in d if mins(b[0]) == 925]
    if not b10 or not b1530:
        continue
    r1 = b10[0][4] / pc - 1
    side = 1 if r1 > 0 else -1
    px = b1530[0][4]
    tr.append((D[i], 100 * side * (d[-1][4] / px - 1), px))
report("\nÚltima media hora en la dirección de la primera", tr)
