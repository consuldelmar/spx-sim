# SPX Sim · agente autónomo

Simulación **sin dinero real** de un agente que opera SPY (el ETF que replica el S&P 500) en largo y en corto, con **1.000 € nuevos cada día**, y que aprende solo de sus aciertos y errores.

**Web:** https://consuldelmar.github.io/spx-sim/

## Cómo funciona

| Proceso | Cuándo | Qué hace |
|---|---|---|
| `tick.yml` | cada 5 min, lunes a viernes, 15:30–22:00 (Madrid) | Lee precio y velas de 5 min (Alpaca, IEX), calcula 13 señales, estima P(sube en 30 min), abre/cierra posiciones con stop loss, take profit y stop dinámico, y aprende de cada predicción comprobada. |
| `nightly.yml` | 23:40 (Madrid), días laborables | Liquida el día, reentrena el modelo con toda la memoria y prueba ~250 combinaciones de parámetros sobre los últimos 15 días. Mueve los parámetros un 40 % hacia la mejor. |
| `warmup.yml` | manual (y automático la primera vez) | Repasa ~70 días reales de historia como si los viviera, para que el agente empiece con experiencia. |

Reglas de la simulación: capital de 1.000 € por día convertido a USD al cambio del BCE, apalancamiento 3x (`LEVERAGE` en `bot/config.py`) con cierre forzoso si una operación pierde el 50 % del capital, sin posiciones de un día para otro (cierre a falta de 10 min), sin entradas los primeros 5 ni los últimos 15 minutos, coste del 0,01 % por lado. Si dentro de una vela se tocan el stop y el objetivo, se asume lo peor.

## Estructura

```
bot/
  config.py     parámetros generales y rejilla de búsqueda
  data.py       Alpaca (precios, reloj, calendario) y EUR/USD (Frankfurter/BCE)
  features.py   las 13 señales
  engine.py     modelo (regresión logística online), gestor de operaciones, ciclo diario
  learn.py      reentreno nocturno y prueba y error de parámetros
  run.py        comandos: tick · nightly · warmup
  publish.py    JSON para la web
docs/           web (GitHub Pages) y docs/data/*.json
state/          memoria del agente (modelo, parámetros, ejemplos, día en curso)
tests/          datos sintéticos para probar sin conexión
```

## Configuración necesaria

1. Secretos del repositorio (Settings → Secrets and variables → Actions): `ALPACA_KEY_ID` y `ALPACA_SECRET_KEY` (cuenta de paper trading de Alpaca).
2. GitHub Pages: Settings → Pages → *Deploy from a branch* → `main` / `/docs`.

## Pruebas locales (sin claves)

```bash
python3 tests/run_sim.py   # calentamiento + 2 días simulados con datos sintéticos (escribe en /tmp)
python3 tests/gaps.py      # ejecuciones perdidas y liquidación tardía
```

## Reiniciar el aprendizaje

Actions → *Calentamiento* → Run workflow → marcar «Repetir». Borra el modelo aprendido y vuelve a entrenar con historia (no borra los días en vivo).

> Simulación con fines de prueba. Resultados pasados o simulados no garantizan resultados futuros.
