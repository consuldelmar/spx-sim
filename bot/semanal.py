"""Informe semanal automático (sin Claude): cifras de la semana de los dos modos.

    python3 -m bot.semanal [AAAA-MM-DD]     # fecha de referencia (por defecto, hoy)

Escribe informes/semana-AAAA-MM-DD.md (fecha = viernes de la semana analizada). Solo lee los JSON de
docs/data; no cambia nada del agente. La interpretación y las propuestas de mejora quedan para el
análisis mensual de Claude.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "docs", "data")
OUT = os.path.join(ROOT, "informes")

DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MOTIVOS = {"cierre_dia": "cierre del día", "take_profit": "objetivo", "stop_loss": "stop",
           "stop_vwap": "stop VWAP/banda", "stop_vwap_banda": "stop VWAP/banda", "relevo_cierre": "relevo a las 15:40", "trailing": "stop dinámico"}

# Referencias de la simulación histórica del momentum (ago 2020 – dic 2026, ver research/NOTAS.md)
MOM_NORMAL = {"acierto": 40.3, "semanas_pos": 45.4, "peor_semana": -13.7}


def load(name: str) -> list:
    p = os.path.join(DATA, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []


def eur(x: float) -> str:
    s = f"{abs(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{'−' if x < 0 else ''}{s} €"


def pct(x: float, signo: bool = True) -> str:
    s = f"{x:+.2f}" if signo else f"{x:.2f}"
    return s.replace(".", ",").replace("-", "−") + " %"


def semana(ref: dt.date) -> tuple[dt.date, dt.date]:
    """Lunes y viernes de la última semana cerrada a fecha ref (si ref es lunes-viernes, la anterior)."""
    viernes = ref - dt.timedelta(days=(ref.weekday() - 4) % 7)
    if ref.weekday() < 5:
        viernes -= dt.timedelta(days=7)
    return viernes - dt.timedelta(days=4), viernes


def resumen_modo(days: list) -> dict:
    if not days:
        return {}
    ini, fin = days[0]["start_eur"], days[-1]["end_eur"]
    peor = min(days, key=lambda d: d["ret_pct"])
    return {"ini": ini, "fin": fin, "ret": (fin / ini - 1) * 100, "ops": sum(d.get("n_trades", 0) for d in days),
            "gan": sum(d.get("wins", 0) for d in days), "peor": peor}


def historial_semanal(days: list) -> list[tuple[str, float]]:
    out: dict[str, list] = {}
    for d in days:
        f = dt.date.fromisoformat(d["date"])
        lunes = (f - dt.timedelta(days=f.weekday())).isoformat()
        out.setdefault(lunes, []).append(d)
    return [(k, (v[-1]["end_eur"] / v[0]["start_eur"] - 1) * 100) for k, v in sorted(out.items())]


def informe(ref: dt.date) -> tuple[str, str] | None:
    lunes, viernes = semana(ref)
    en = lambda d: lunes.isoformat() <= d["date"] <= viernes.isoformat()  # noqa: E731
    mdays = [d for d in load("mom_days.json") if en(d)]
    cdays = [d for d in load("days.json") if en(d)]
    if not mdays and not cdays:
        return None
    mtr = [t for t in load("mom_trades.json") if en(t)]
    ctr = [t for t in load("trades.json") if en(t)]
    m, c = resumen_modo(mdays), resumen_modo(cdays)
    spy = 1.0
    for d in mdays:
        spy *= 1 + d.get("spy_ret_pct", 0) / 100
    spy = (spy - 1) * 100

    L = [f"# Semana del {lunes.strftime('%d/%m')} al {viernes.strftime('%d/%m/%Y')} · informe automático", "",
         "Generado por GitHub Actions con `bot/semanal.py` a partir de `docs/data/*.json`. Solo cifras: "
         "la interpretación y las propuestas van en el análisis mensual.", ""]

    # En pocas palabras
    L += ["## En pocas palabras", ""]
    frases = []
    if m:
        frases.append(f"El **momentum** pasó de {eur(m['ini'])} a {eur(m['fin'])} ({pct(m['ret'])}) con "
                      f"{m['ops']} operación(es).")
    if c:
        frases.append(f"El **conservador** pasó de {eur(c['ini'])} a {eur(c['fin'])} ({pct(c['ret'])}) con "
                      f"{c['ops']} operación(es).")
    if mdays:
        frases.append(f"El SPY se movió un {pct(spy)} en la semana.")
    if m and m["ops"] < 3:
        frases.append("Con tan pocas operaciones, una semana no dice casi nada: lo que cuenta es la acumulación.")
    if m and m["ret"] <= MOM_NORMAL["peor_semana"]:
        frases.append(f"Ojo: el momentum ha perdido más que su peor semana histórica ({pct(MOM_NORMAL['peor_semana'])}).")
    L += [" ".join(frases), ""]

    # Resumen
    L += ["## Resumen", "", "| | Inicio | Final | Semana | Operaciones | Ganadoras |", "|---|---|---|---|---|---|"]
    if m:
        L.append(f"| Momentum | {eur(m['ini'])} | {eur(m['fin'])} | **{pct(m['ret'])}** | {m['ops']} | {m['gan']} |")
    if c:
        L.append(f"| Conservador | {eur(c['ini'])} | {eur(c['fin'])} | **{pct(c['ret'])}** | {c['ops']} | {c['gan']} |")
    if mdays:
        L.append(f"| SPY | | | {pct(spy)} | | |")
    L.append("")

    # Momentum
    if mdays:
        L += ["## Momentum", "", "| Día | Rupturas | Tomadas | Resultado | Sin filtro | Apalanc. | SPY |",
              "|---|---|---|---|---|---|---|"]
        for d in mdays:
            f = dt.date.fromisoformat(d["date"])
            L.append(f"| {DIAS[f.weekday()]} {f.day}/{f.month} | {d.get('breakouts', 0)} | {d.get('taken', 0)} | "
                     f"{pct(d['ret_pct'])} | {pct(d.get('base_ret_pct', 0))} | "
                     f"{str(round(d.get('lev', 0), 2)).replace('.', ',')}x | {pct(d.get('spy_ret_pct', 0))} |")
        rup = sum(d.get("breakouts", 0) for d in mdays)
        tom = sum(d.get("taken", 0) for d in mdays)
        L += ["", f"- Rupturas: {rup}; tomadas {tom}" + (f" ({tom / rup * 100:.0f} %)" if rup else "") + "."]
        if mtr:
            gan = sum(1 for t in mtr if t["pnl_eur"] > 0)
            L.append(f"- Operaciones ganadoras: {gan} de {len(mtr)} ({gan / len(mtr) * 100:.0f} %; "
                     f"lo normal es ~{MOM_NORMAL['acierto']:.0f} %).")
            L.append("- Motivos de cierre: " + ", ".join(f"{MOTIVOS.get(k, k)} ×{v}"
                                                         for k, v in Counter(t["reason"] for t in mtr).items()) + ".")
        L.append(f"- Peor día: {m['peor']['date']}, {pct(m['peor']['ret_pct'])}.")
        L.append("- «Sin filtro» = lo que habría dado el día tomando todas las rupturas (efecto del filtro).")
        L.append("")

    # Conservador
    if cdays:
        L += ["## Conservador", "", "| Día | Intradía | Cierre | Total | Operaciones | Comprar y mantener |",
              "|---|---|---|---|---|---|"]
        for d in cdays:
            f = dt.date.fromisoformat(d["date"])
            L.append(f"| {DIAS[f.weekday()]} {f.day}/{f.month} | {eur(d.get('pnl_intradia', 0))} | "
                     f"{eur(d.get('pnl_cierre', 0))} | **{eur(d['pnl_eur'])}** | {d.get('n_trades', 0)} | "
                     f"{pct(d.get('bh_pct', 0))} |")
        intr = sum(d.get("pnl_intradia", 0) for d in cdays)
        cier = sum(d.get("pnl_cierre", 0) for d in cdays)
        pred = sum(d.get("pred_n", 0) for d in cdays)
        ok = sum(d.get("pred_ok", 0) for d in cdays)
        L += ["", f"- Por estrategia: intradía {eur(intr)}, reversión de cierre {eur(cier)}."]
        if pred:
            L.append(f"- Acierto de las predicciones del modelo: {ok} de {pred} ({ok / pred * 100:.0f} %).")
        if ctr:
            L.append("- Motivos de cierre: " + ", ".join(f"{MOTIVOS.get(k, k)} ×{v}"
                                                         for k, v in Counter(t["reason"] for t in ctr).items()) + ".")
            L.append(f"- Relevos a las 15:40: {sum(1 for t in ctr if t['reason'] == 'relevo_cierre')}.")
        L.append("")

    # Semanas anteriores
    hm = dict(historial_semanal(load("mom_days.json")))
    hc = dict(historial_semanal(load("days.json")))
    semanas = sorted(set(hm) | set(hc))[-8:]
    if len(semanas) > 1:
        L += ["## Semanas anteriores", "", "| Semana del | Momentum | Conservador |", "|---|---|---|"]
        for s in semanas:
            f = dt.date.fromisoformat(s)
            L.append(f"| {f.day}/{f.month} | {pct(hm[s]) if s in hm else '—'} | {pct(hc[s]) if s in hc else '—'} |")
        L.append("")

    L += ["> Simulación sin dinero real. Resultados pasados o simulados no garantizan resultados futuros.", ""]
    return viernes.isoformat(), "\n".join(L)


def main() -> int:
    ref = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date.today()
    res = informe(ref)
    if not res:
        print("Sin datos para esa semana")
        return 0
    fecha, md = res
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"semana-{fecha}.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(md)
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
