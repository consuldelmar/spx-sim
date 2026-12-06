# SPX Sim · agente autónomo

Simulación **sin dinero real** de un agente que opera SPY (el ETF que replica el S&P 500) en largo y en corto, con **1.000 € nuevos cada día**, y que aprende solo de sus aciertos y errores.

**Web:** https://consuldelmar.github.io/spx-sim/

## Modos

### Momentum (5x, capital compuesto) — `bot/momentum.py`, `bot/mom_run.py`

- "Zona de ruido" (Zarattini, Aziz y Barbon, 2024): las bandas son la apertura (o el cierre de ayer) ± el movimiento medio a esa hora en los últimos 14 días.
- A las :00 y :30, desde las 10:00 NY, entra a favor si el precio sale de la zona. Stop en el VWAP o la banda; cierre al final del día.
- Filtro: una regresión logística (en Python puro), reentrenada cada mes con todas las rupturas pasadas, solo deja operar si la probabilidad de acierto es ≥ 0,35.
- Empieza con 1.000 € y cada día opera con el capital del cierre anterior, a 5x. Cierre forzoso si una operación pierde el 50 %.
- VIX diario de CBOE (si falla, Yahoo).
- Simulación histórica (ago 2020 – dic 2026, spread de 1 punto): 1.000 € → ~3.600 €, positivo todos los años salvo 2026 (≈ −3 %). Gana ~40 % de las operaciones y cierran en positivo ~45 % de las semanas. Detalles en `research/NOTAS.md`.

### Conservador (3x, 1.000 € nuevos cada día)

Dos estrategias sobre el mismo capital diario (1.000 €, apalancamiento 3x):

1. **Intradía (9:35–15:40 NY).** Un modelo online estima la probabilidad de que SPY toque antes +1,5·ATR que −1,5·ATR (ATR de velas de 5 min) en la próxima hora. Solo entra si la ventaja supera el umbral aprendido más el peso del spread frente a la volatilidad. Stop loss, take profit y stop dinámico; cierra a las 15:40.
2. **Reversión de final de sesión (15:40–16:00 NY).** Va contra el movimiento del día hasta el cierre. Se sigue en la sombra a diario y solo se usa si sus últimos 40 días suman positivo.

| Proceso | Cuándo | Qué hace |
|---|---|---|
| `tick.yml` | cada 5 min, lunes a viernes, 15:30–22:00 (Madrid) | Lee precio y velas (Alpaca, IEX), decide, gestiona stops y aprende de cada predicción resuelta. |
| `nightly.yml` | 23:40 (Madrid), días laborables | Liquida el día, reentrena el modelo y prueba ~250 combinaciones de parámetros sobre los últimos 15 días **con las predicciones que el modelo hizo en su momento**; mueve los parámetros un 40 % hacia la mejor. |
| `warmup.yml` | manual | Repasa historia real como si la viviera (modo `conservador`: ~1 año; modo `momentum`: desde 2020). |
| `research.yml` | manual | Descarga datos para investigación (rama temporal) o la borra. |

Costes: spread de un CFD del S&P 500, 1 punto por operación completa (eToro ~1; XTB ~0,4–0,6), sin comisión ni financiación nocturna (no se mantiene de un día a otro). Si en una vela se tocan stop y objetivo, se asume lo peor.

## Validación (6/12/2026)

Backtest walk-forward con 15 meses de datos reales (aprendizaje online y búsqueda nocturna cada día). Diseño elegido en el periodo de desarrollo (oct 2025 – jun 2026) y comprobado en el de prueba (jul – dic 2026). 1.000 €/día, 3x, spread de 1 punto:

| Versión | Desarrollo (187 días) | Prueba (110 días) |
|---|---|---|
| Original (dirección a 30 min, sin filtro de coste) | −690 € | −113 € |
| Actual | +2 € | +263 € |

Detalles y scripts en `research/`.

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
research/       backtest walk-forward e informe por ventanas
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
