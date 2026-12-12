# Notas para Claude · SPX Sim

Simulación sin dinero real sobre SPY. Léelas antes de tocar nada; el README describe el sistema,
`research/NOTAS.md` la investigación y `informes/` los análisis semanales.

## Reglas del dueño (no las cambies por tu cuenta)

- **No cambies la lógica de trading, los parámetros ni los modelos sin que Cónsul lo pida.** Propón, valida
  y deja que decida.
- **No quites el modo conservador** ni lo dejes solo «en sombra» o sin capital: quiere seguir mejorándolo
  y usarlo como comparación, aunque el backtest de 6 años sea negativo.
- Los dos modos usan **capital compuesto** desde 1.000 € (el README todavía dice «1.000 € nuevos cada día»
  para el conservador: está desfasado).
- Momentum: 5x fijo hasta el 11/12/2026; desde el 14/12/2026, min(5, 0,05 ÷ volatilidad diaria de 14 días).
- No ampliar a Nasdaq (QQQ).
- Cuentas en euros; coste simulado de 1 punto de spread por operación (como un CFD en XTB o eToro).
- Que funcione sin gastar tokens: Claude solo para mantenimiento y análisis.
- Explicaciones para Cónsul: primero en lenguaje sencillo, sin jerga, y luego el detalle técnico.

## Cómo corre

- `tick.yml` cada 5 min con el mercado abierto. El reloj principal es **cron-job.org** (lo configuró
  Cónsul), que lanza `workflow_dispatch`; el `schedule` del propio workflow es respaldo y además la cadena
  se reprograma sola.
- Vigía propio dentro de `tick.yml`: si los ticks se paran con el mercado abierto, abre un issue con la
  etiqueta `vigia`. El panel general (`consuldelmar/vigia`) también lo lee.
- `nightly.yml` llega con horas de retraso; da igual porque el primer tick tras el cierre ya liquida.
- `torneo.yml`: compara variantes del conservador cada noche y mantiene la titular.
- `research.yml`: descarga datos a la rama temporal `research-data` (y `accion=borrar` al terminar).
- `semanal.yml` (sábados 09:07 Madrid, sin Claude): `bot/semanal.py` escribe las cifras de la semana en
  `informes/semana-AAAA-MM-DD.md`.
- Tarea programada de Claude «Análisis mensual SPX Sim» (Sonnet), el día 1 de cada mes: lee los informes
  semanales del mes, interpreta y propone como máximo 3 mejoras en `informes/mes-AAAA-MM.md`. Se pasó de
  semanal a mensual para gastar menos cuota de Claude.

## Validar una idea de estrategia

Método de `research/`: elegir con un periodo y confirmar con otro distinto (walk-forward). Vigila las
fugas: ninguna variable puede usar datos del propio día que aún no se conocían.

## Pruebas (sin claves, datos sintéticos en /tmp)

```bash
python3 tests/run_sim.py
python3 tests/gaps.py
python3 tests/relevo.py
python3 tests/torneo_test.py
```

## Datos

- Web: `docs/` (GitHub Pages) con `docs/data/*.json` (`days.json` conservador, `mom_days.json` momentum…).
- Estado del agente: `state/` (`momentum.json`, `mom_rows.json` con el resultado de todas las rupturas…).
- Commits de ticks frecuentes: al subir, usa `git pull --rebase` y reintenta (hay `_commit.sh`).
