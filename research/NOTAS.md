# Notas de investigación

## 2026-12-12 · ¿Sirve lo que aprenden los agentes?

**Conservador** (`research/backtest.py` con velas de 5 min hechas con las de 1 min, jun 2024 – dic 2026, 3x, compuesto):

| Variante | Jun 2024 – jun 2025 | Jul 2025 – dic 2026 | Acierto de la predicción |
|---|---|---|---|
| **Actual** (aprende a predecir + ajusta stops/objetivos cada noche con 15 días) | **768 €** | **1.151 €** | 49,8 % / 51,4 % |
| Stops y objetivos fijos (`FIX_…` = valores por defecto) | 610 € | 897 € | igual |
| Modelo congelado (`ONLINE_LR=0 NIGHTLY_LR=0`: no aprende a predecir) | 681 € | 1.162 € | 50,8 % / 50,9 % |
| Ajuste nocturno con 60 días (`SEARCH_DAYS=60`) | 563 € | 929 € | igual |

- El ajuste nocturno de stops, objetivos y umbral (aprender de cómo salieron las operaciones) sí ayuda en los dos periodos, y con 15 días mejor que con 60.
- Aprender a predecir no mejora el acierto: se queda en el 49–52 % todos los semestres, igual que con el modelo congelado.
- Aun así, el conjunto pierde en el primer periodo: el aprendizaje reduce pérdidas, pero no crea una ventaja.
- Relevo de las 15:40 (no cerrar y reabrir en el mismo sentido): 873 → 884 € en los 631 días; cambia 29 días y no empeora ninguno.

**Momentum** (filas de `state/mom_rows.json`, apalancamiento según volatilidad):

| Filtro | 2021–2023 | 2024–2026 |
|---|---|---|
| Sin filtro | x2,02 (caída 29 %) | x0,64 (caída 53 %) |
| **Reentrenado cada mes (actual)** | **x2,26 (14 %)** | **x1,40 (19 %)** |
| Reentrenado cada año | x2,01 | x1,49 |
| Congelado con datos hasta 2023 | — | x1,47 |

- Aprender de las rupturas pasadas es lo que hace rentable al momentum. Reentrenar cada mes en vez de una vez apenas cambia el resultado: lo aprendido es estable.

## 2026-12-12 · ¿Revisar cada minuto en vez de cada 5? (conservador)

`research/cadencia.py`: velas reales de 1 min de SPY (IEX, `research.yml` con timeframe=1Min), de jun 2024 a dic 2026 (631 días). Las velas de 5 min se construyen con las de 1 min, así que el modelo, el aprendizaje y los parámetros son idénticos en todas las variantes; solo cambia cada cuánto se actúa. Capital compuesto, 3x, 1 punto de spread.

| Variante | Desarrollo (jun 2024 – jun 2025) | Prueba (jul 2025 – dic 2026) | Ops/día (prueba) | Acierto (prueba) |
|---|---|---|---|---|
| **Cada 5 min (actual)** | **1.000 → 768 €** | **1.000 → 1.138 €** | 3,72 | 42,9 % |
| Stops con velas de 1 min (stop dinámico cada 5) | 752 € | 1.136 € | 3,72 | 42,8 % |
| Stops y stop dinámico cada minuto | 537 € | 748 € | 4,00 | 32,9 % |
| El agente actual ejecutado cada minuto | 545 € | 766 € | 4,13 | 39,9 % |
| Todo cada minuto (decisiones, stops y stop dinámico) | 422 € | 621 € | 4,72 | 33,4 % |

**Conclusiones:**

- Actuar cada minuto empeora mucho en los dos periodos. El modelo predice a 1 hora con señales de velas de 5 min: dentro de esos 5 minutos la señal apenas cambia, pero el precio sí, así que cruza el umbral más veces por puro ruido. Resultado: más operaciones, peor acierto y más spread.
- Mover el stop dinámico cada minuto es lo peor: el ruido de 1 minuto lo toca antes de tiempo.
- Revisar los stops con más detalle (sin mover más el stop dinámico) no cambia nada.
- En el momentum ya se vio lo mismo: revisar el stop cada 5 min en vez de cada 30 deja x1,16 frente a x4,04 (ver «Rejilla de 45 salidas»). Sus entradas solo se miran a HH:00 y HH:30.
- **Se mantienen los 5 minutos.**

## 2026-12-06 · Modo predictivo con patrones (velas y formaciones)

**Pregunta:** ¿un modelo con patrones clásicos predice mejor que el modo conservador?

**Datos:** velas de 5 min de SPY (IEX) del 27/07/2020 al 04/12/2026, unas 122.000 velas y 1.598 días.

**Variables (`bot/patterns.py`, 72 en total):**

- velas japonesas: envolventes, martillo / estrella fugaz, doji, inside y outside bar, tres soldados y tres cuervos, estrellas de la mañana y de la tarde, marubozu, rachas;
- velas de 15 y 30 min;
- estructura de máximos y mínimos y rango de apertura (30 min);
- pivotes y niveles de ayer, números redondos, dobles techos y suelos;
- compresión, Bollinger, MACD, RSI, estocástico, canales de regresión de 1 h y 2 h, fuerza de tendencia (DMI);
- bandas VWAP, volumen, gap y calendario.

**Método:** walk-forward. Cada mes se reentrena con todo lo anterior y se predice el mes siguiente. Se eligió en el periodo de desarrollo (jul 2021 – jun 2025) y se comprobó en el de prueba (jul 2025 – dic 2026). Coste: 1 punto de spread por operación, apalancamiento 3x, 1.000 €/día.

**Resultados:**

| Objetivo | Modelo | AUC desarrollo | AUC prueba | Acierto si \|p−0,5\| ≥ 0,06 (desarrollo / prueba) |
|---|---|---|---|---|
| ±1,5 ATR, 1 h | logística | 0,515 | 0,502 | 53,2 % / 50,7 % |
| ±1,5 ATR, 1 h | LightGBM | 0,512–0,516 | 0,503–0,508 | 51,7–53,8 % / ~50 % |
| ±3 ATR, 2 h | logística | 0,516 | 0,523 | 53,2 % / 52,7 % |
| ±3 ATR, 2 h | LightGBM regularizado | 0,522 | 0,528 | 54,2 % / 55,8 % |

- A 1 hora, los patrones **no predicen** fuera de muestra.
- A 2 horas hay una señal pequeña pero estable (AUC ~0,52). Operándola con el spread incluido:
  - la mejor regla del desarrollo (umbral 0,12) gana casi todo en 2021–2022 (mercado bajista y volátil);
  - desde 2023 apenas opera (0,01–0,08 operaciones al día) y en prueba queda en ~0 € (−14 € / +4 €);
  - con umbrales más bajos pierde.
- Como filtro del modo conservador (entrar solo si coincide la dirección) empeora el desarrollo: −102 € y −13 € frente a +2 €.

**Conclusión:** los patrones clásicos tienen, como mucho, una ventaja de 2–3 puntos sobre el azar a 2 horas. Eso no basta para cubrir el spread de forma consistente. No se ha desplegado como modo de trading.

**Reproducir:**

```
python3 -m research.patterns_dataset bars.json.gz pat.npz 3.0 24
python3 -m research.pattern_wf pat.npz pred.npz num_leaves=7 min_data_in_leaf=1500 n_estimators=150
K=3 H=24 python3 -m research.pattern_eval pat.npz pred.npz --thr 0.06,0.08,0.1,0.12
```

## 2026-12-06 · Modo conservador (v2) en 6 años

Backtest walk-forward completo con aprendizaje online y búsqueda nocturna (`research/backtest.py`), 2020-07 a 2026-12, con 1.000 €/día, 3x y 1 punto de spread.

| Año | v2 total | Intradía | Reversión de cierre | Sin mejoras de modelo* | Comprar y mantener intradía (3x) |
|---|---|---|---|---|---|
| 2020 (desde jul) | −257 € | −201 € | −56 € | −266 € | −242 € |
| 2021 | −199 € | −102 € | −97 € | −668 € | +243 € |
| 2022 | −859 € | −825 € | −33 € | −934 € | −127 € |
| 2023 | −135 € | −130 € | −6 € | −809 € | +519 € |
| 2024 | −240 € | −135 € | −104 € | −292 € | −9 € |
| 2025 | −128 € | −155 € | +27 € | −615 € | +276 € |
| 2026 | +200 € | +154 € | +46 € | −184 € | −155 € |
| **2021–2026** | **−1.360 €** | −1.193 € | −167 € | −3.501 € | +747 € |

\*Etiqueta de dirección a 30 min, sin filtro de coste ni reversión de cierre (con la búsqueda nocturna corregida).

**Conclusiones:**

- Las mejoras reducen mucho las pérdidas (−1.360 € frente a −3.501 €), pero el modo conservador **no es rentable a largo plazo**. Solo 2026 sale positivo.
- La validación de 15 meses quedó dentro de un régimen favorable y fue engañosa.
- La reversión de cierre solo funcionó en 2025–2026: era un efecto de ese periodo, no algo duradero.

## 2026-12-08 · Momentum con SPY SIP 2016-2026 (años no vistos) y factores nuevos

Datos: velas SIP de 5 min de Alpaca desde 2016 (gratis con más de 15 min de antigüedad; `research-extra.yml`), VIX/VIX9D/VIX3M de CBOE y fechas de Fed (federalreserve.gov), IPC y empleo (ALFRED) en `research/data/`. Motor de vivo, filtro reentrenado cada mes desde 2017 (`research/momentum_factors.py`). Resultados desde enero de 2017, compuesto desde 1.000 €.

| Variante | 2017-2026 | Anual | Caída máx. | 2017-2020 | 2021-2026 | Años + |
|---|---|---|---|---|---|---|
| SPY comprar y mantener (sin dividendos) | 3.225 | 12,6 % | 34 % | 1.672 | 1.929 | 8/10 |
| Momentum 5x fijo (como en vivo) | 1.638 | 5,1 % | 53 % | **642** | 2.550 | 7/10 |
| + calendario (Fed, IPC, empleo) | 2.053 | | 53 % | 589 | 3.488 | |
| + estructura del VIX | 1.657 | | 49 % | 658 | 2.518 | |
| **Momentum con apalancamiento según volatilidad** (min(5, 0,05 / vol. 14 días)) | **2.246** | 8,5 % | **22 %** | 1.043 | 2.154 | 8/10 |
| **50 % SPY + 50 % momentum ajustado** | **2.911** | 11,4 % | **21 %** | 1.368 | 2.128 | **10/10** |

Con SIP desde 2020-07 y el filtro desde 2021 (como en vivo): 1.000 → 4.124 € en 2021-2026 (con IEX: 3.541 €), así que la fuente de datos no explica las diferencias.

**Conclusiones:**

- En años que el modelo no había visto (2017-2020), el momentum a 5x fijo pierde un 36 %. Casi todo es marzo de 2020 (−34 % en un mes; −24 % el 18/3): con volatilidad extrema, 5x fijo es demasiado.
- Ajustar el apalancamiento a la volatilidad (como en el artículo original) es la mejora clara: misma lógica de entrada, caída máxima de 53 % a 22 %, y 2017-2020 pasa de −36 % a +4 %. A cambio gana menos en años volátiles con tendencia (2022).
- En 10 años, el momentum solo NO bate al SPY en rentabilidad. La mezcla 50/50 con el SPY casi iguala su rentabilidad (11,4 % frente a 12,6 % anual) con caída de 21 % frente a 34 % y ningún año negativo.
- Calendario y estructura del VIX: resultados mixtos (ayudan en 2021-2026, no en 2017-2020). No se incorporan.

## 2026-12-07 · Cartera de tendencia diaria (estilo fondos de futuros) y combinaciones

`research/trend.py` con ETF diarios de Yahoo (`research-yahoo.yml`): SPY, EFA, EEM, EWJ, EZU, IWM, TLT, IEF, GLD, SLV, DBC, UUP, VNQ (sin Nasdaq); liquidez = BIL. Señal mensual = media de signos a 1, 3 y 12 meses; pesos ∝ 1/volatilidad; un día de retraso; coste 0,05 % por rotación. En dólares, con dividendos.

| 2010 – dic 2026 | 1.000 → | Anual | Caída máx. | Sharpe |
|---|---|---|---|---|
| SPY comprar y mantener | 8.678 | 13,6 % | 34 % | 0,75 |
| 60 % SPY / 40 % bonos | 4.673 | 9,6 % | 21 % | 0,83 |
| Tendencia A (solo compras, sin apalancamiento) | 1.695 | 3,2 % | 6 % | 0,43 |
| Tendencia B (compras y ventas, 10 % vol, CFD con recargo 2 %) | 742 | −1,8 % | 53 % | −0,21 |

| 2021 – dic 2026 | 1.000 → | Anual | Caída máx. | Sharpe | Correlación con SPY |
|---|---|---|---|---|---|
| SPY | 2.079 | 13,2 % | 25 % | 0,64 | 1 |
| Momentum 5x | 3.541 | 23,9 % | 22 % | 0,84 | 0,05 |
| **50 % SPY + 50 % momentum 5x** | **2.894** | **19,7 %** | **12 %** | **1,03** | 0,58 |
| 50 % tendencia A + 50 % momentum | 2.273 | 14,9 % | 10 % | 0,89 | 0,14 |

**Conclusiones:**

- La cartera de tendencia no bate al SPY: solo compras es muy estable (caída 6 %) pero rinde poco; con ventas y financiación de CFD pierde. La tendencia tuvo una mala década 2010-2019.
- El momentum intradía casi no se mueve con el SPY (correlación 0,05) y gana en años bajistas (2022: +61 % frente a −18 %). Combinarlo con el SPY reduce la caída a la mitad y da 6 de 6 años positivos.
- Reservas: el momentum se diseñó con estos datos y en 2012-2019 apenas ganaba; la combinación hereda ese riesgo.

## 2026-12-07 · Modo momentum: ¿qué apalancamiento?

`research/momentum_lev.py`: mismo motor que en vivo en SPY, desde 1.000 € en 2021, compuesto. El filtro y las operaciones no cambian; solo el tamaño.

| Apalancamiento | 1.000 € → (2021-26) | Caída máx. | Peor día | 2026 |
|---|---|---|---|---|
| 1x | 1.329 € | 4 % | −1,4 % | 0 % |
| 2x | 1.739 € | 9 % | −2,7 % | 0 % |
| 3x | 2.239 € | 13 % | −4,1 % | −1 % |
| **5x (vivo)** | **3.541 €** | **22 %** | **−6,8 %** | **−3 %** |
| 7x | 5.272 € | 31 % | −9,6 % | −5 % |
| 10x | 8.576 € | 43 % | −13,7 % | −10 % |
| 15x | 14.551 € | 61 % | −20,5 % | −20 % |
| 20x | 17.586 € | 74 % | −27,4 % | −33 % |

**Conclusiones:** en el histórico, más apalancamiento siempre da más capital final (no salta ningún stop de margen), pero la caída máxima crece casi en proporción y el beneficio extra se frena a partir de 15x. Con datos de 2012-2019 la ventaja era ≈0 tras costes: si el futuro se parece a esos años, un apalancamiento alto multiplica las pérdidas por costes. Se mantiene 5x.

## 2026-12-07 · Conservador: ¿stop dinámico más ajustado?

Backtest de 6 años (v2), fijando la distancia del stop dinámico (`FIX_trail_atr=…`) o moviendo el stop a la entrada al ir 1 ATR a favor (`BE=1.0`). Resto de parámetros, búsqueda nocturna normal.

| Variante | 2021–2026 (1.000 €/día fijos) | 2026 | Operaciones | Acierto |
|---|---|---|---|---|
| **Actual** (~3,7 ATR, elegido cada noche) | **−1.360 €** | **+200 €** | 3.258 | 36,6 % |
| 2 ATR (~3 $) | −1.401 € | +84 € | 2.537 | 36,7 % |
| 1,5 ATR (~2,3 $) | −1.729 € | −12 € | 2.989 | 34,8 % |
| 1 ATR (~1,5 $) | −1.787 € | −174 € | 3.398 | 33,3 % |
| Stop a la entrada al ir 1 ATR a favor | −2.316 € | −282 € | 4.603 | 33,7 % |

**Conclusiones:** apretar el stop no mejora. A 2 ATR queda casi igual; más cerca empeora, porque los rebotes normales del SPY (2-3 $) cierran operaciones que luego habrían seguido a favor, y cada operación extra paga spread. Poner el stop en la entrada es lo peor: muchas más operaciones pequeñas.

## 2026-12-07 · Modo momentum en otros índices y acciones

`research/momentum_multi.py`: el mismo motor que en vivo (zona de ruido + filtro mensual, 5x, compuesto) desde 1.000 € en 2021. Datos: Alpaca IEX ajustados por splits (EE. UU.) y Dukascopy (DAX, IBEX, sesión 9:00-17:30). Se excluye el Nasdaq a petición del usuario. Coste = spread de CFD ida y vuelta en % del precio.

| Activo | Coste | 1.000 € → (2021-26) | Caída máx. | Acierto | Años positivos |
|---|---|---|---|---|---|
| SPY | ~0,02 % (vivo) | 3.541 € | 22 % | 41 % | 5/6 |
| TSLA | 0.10 % | 1.065 € | 91 % | 37 % | 2/6 |
| IBEX | 0.05 % | 1.010 € | 14 % | 35 % | 2/6 |
| DAX | 0.02 % | 736 € | 46 % | 38 % | 2/6 |
| DIA | 0.02 % | 711 € | 38 % | 30 % | 0/5 |
| AAPL | 0.10 % | 647 € | 48 % | 32 % | 2/6 |
| GOOGL | 0.10 % | 348 € | 67 % | 33 % | 1/6 |
| JPM | 0.10 % | 291 € | 74 % | 28 % | 2/6 |
| LLY | 0.10 % | 291 € | 74 % | 32 % | 3/6 |
| IWM | 0.03 % | 274 € | 81 % | 34 % | 0/6 |
| NVDA | 0.10 % | 163 € | 87 % | 35 % | 1/6 |
| AMZN | 0.10 % | 152 € | 87 % | 32 % | 0/6 |
| META | 0.10 % | 140 € | 89 % | 34 % | 0/6 |
| XOM | 0.10 % | 95 € | 92 % | 32 % | 1/6 |
| MSFT | 0.10 % | 63 € | 94 % | 33 % | 1/6 |

Con coste bajo (0,02 %, poco realista para CFD de acciones): TSLA 39.246 € (caída 82 %, años + 4/6); AAPL 2.608 € (caída 52 %, años + 3/6); NVDA 946 € (caída 75 %, años + 3/6); META 672 € (caída 78 %, años + 1/6); MSFT 388 € (caída 69 %, años + 2/6); AMZN 208 € (caída 88 %, años + 2/6).

**Conclusiones:**

- Solo el SPY es robusto. Ningún otro activo mejora el % de acierto (todos 28-41 %).
- Dow (DIA) y Russell (IWM) pierden; DAX pierde; IBEX queda plano porque el filtro descarta casi todo.
- Acciones: con costes reales de CFD (~0,10 %) todas pierden. Con coste bajo, TSLA y AAPL ganan, pero casi todo sale de 2022 (TSLA ×25 ese año, −44 % en 2024) y con caídas de 52-82 %: lotería, no ventaja estable.
- El efecto parece propio del índice amplio (flujos de cobertura y rebalanceo que se concentran en él); en acciones sueltas domina el ruido propio (resultados, noticias).

## 2026-12-07 · ¿Hay patrones que se cumplan el 60-70 %?

`research/patrones60.py`, SPY 2020-07 a 2026-12, 1 punto de spread, 3x, 1.000 €/día.

| Patrón | Se cumple | Resultado 6 años | Años positivos |
|---|---|---|---|
| Hueco pequeño (0,1-0,3 %) se cierra; operar contra él, salir al cierre si no | 72 % (acierto 74 %) | −458 € | 1/7 |
| Igual con stop 1:1 | 52 % | −133 € | 3/7 |
| Dirección al azar, objetivo 0,2 % y stop 1 % | 69 % | −2.049 € | 0/7 |
| Largo de apertura a cierre tras 3 días bajistas | 52 % | +350 € (148 días) | 4/7 |
| Última media hora en la dirección de la primera | 43 % | −1.533 € | 0/7 |

**Conclusiones:**

- Los patrones de 60-70 % existen, pero el % alto sale de cobrar poco cuando aciertan y perder mucho cuando fallan (hueco: +0,17 % frente a −0,59 %). Un objetivo pequeño con stop grande da 69 % de acierto incluso al azar.
- Lo que decide es acierto × ganancia media frente a fallo × pérdida media, después de costes. Ninguno lo supera de forma estable.
- El rebote tras 3 días bajistas es lo único positivo, pero con pocos casos y solo 4 de 7 años: compatible con el azar.

## 2026-12-07 · Conservador: ¿take profit o sin take profit?

Mismo backtest de 6 años (v2, 3x, 1 punto de spread), cambiando solo los valores de take profit que prueba la búsqueda nocturna (`GRID_tp_atr=…` / `FIX_tp_atr=…` en `research/backtest.py`).

| Variante | 2021–2026 (1.000 €/día fijos) | 2026 | Take profits | Ganancia media | Caída máx. (6 años, compuesto) |
|---|---|---|---|---|---|
| **Actual** (TP 1,5–6 ATR) | **−1.360 €** | **+200 €** | 405 | +0,71 % | 88 % |
| Opción TP 10 ATR | −1.455 € | +16 € | 237 | +0,71 % | 87 % |
| Opción "sin TP" (99 ATR) | −1.502 € | −50 € | 108 | +0,65 % | 87 % |
| Siempre sin TP | −2.225 € | −120 € | 0 | +0,56 % | 93 % |

**Conclusiones:**

- Quitar el take profit empeora: el stop dinámico a ~3,7 ATR devuelve parte de la ganancia antes de cerrar, y la ganancia media baja de 0,71 % a 0,56 %.
- Dar la opción "sin TP" a la búsqueda nocturna tampoco ayuda: la elige a menudo (68 % de las noches) por rachas de 15 días que luego no se repiten.
- Por años hay mejoras sueltas (2022, 2025), pero sin patrón estable: es ruido.
- Se mantiene la rejilla actual. El límite del modo conservador sigue siendo la predicción (~51 %), no las salidas.

## 2026-12-06 · IBEX 35 con información de Asia y EE. UU.

**Datos:**

- Dukascopy (CFD Spain 35, que sigue al IBEX al contado con una correlación de 0,93 en velas de 5 min): velas de 5 min de 2018 a 2026, 2.284 sesiones.
- DAX y S&P 500 en velas de 5 min; Japón y Hong Kong en velas de 1 h.
- Yahoo, datos diarios: KOSPI, Nikkei, S&P 500 y VIX.
- Coste: spread de 5 puntos por operación completa (XTB SPA35; Plus500 ~13).

**Validación:** walk-forward con reentreno mensual o trimestral. Se eligió en el periodo de desarrollo (2019–2023) y se comprobó en el de prueba (2024 – dic 2026). Siempre 1.000 €/día.

**1. Modelos diarios** (apertura → cierre, con 23 variables previas a la apertura):

- Variables: movimiento nocturno del S&P 500 (tarde y madrugada), DAX, Japón y Hong Kong hasta las 8:00, KOSPI y Nikkei del día, gap, premercado del IBEX, VIX, tendencia y día de la semana.
- Las correlaciones con el resultado de la sesión son pequeñas y **cambian de signo** según el periodo: 2018–21 positivas (el gap continúa), 2022–23 negativas (se revierte), 2024–26 ligeramente negativas.
- Logística, LightGBM, ExtraTrees, RandomForest y su media: en desarrollo, acierto del 50–51,5 % y todos pierden (−600 a −2.200 €, 3x).
- En prueba ganan (54–58 %), pero "siempre largo" también ganó +1.008 € (IBEX alcista en 2024–26): aprenden el sesgo del mercado, no una ventaja.

**2. Modelo intradía** (5 min, 107 variables: 72 de patrones, 12 de mercados cruzados y 23 previas a la apertura):

- Objetivos: ±1,5 ATR en 1 h y ±3 ATR en 2 h.
- AUC en desarrollo: 0,500–0,507 (sin capacidad de predicción). En prueba: 0,517 a 2 h, una señal mínima.
- El spread pesa demasiado: la mejor configuración del desarrollo (LightGBM a 2 h, umbral 0,08, adaptativo) ganó +340 € en 5 años con 0,12 operaciones al día, y en prueba **no hizo ninguna operación**.
- La regla de "aprender de los errores" (exigir más ventaja tras una mala racha de 20 operaciones) reduce siempre las pérdidas de las configuraciones que pierden, pero no crea ventaja.

**3. Reglas clásicas** (una operación al día; todas pierden en ambos periodos):

| Regla | Desarrollo | Prueba |
|---|---|---|
| Ruptura del rango de apertura (30 min) | −2.018 € | −596 € |
| Ruptura del rango de apertura con stop a mitad | −1.453 € | −339 € |
| Cerrar el gap | −733 € | −286 € |
| Seguir el gap | −854 € | −231 € |
| Seguir a EE. UU. a las 15:45 | −619 € | −440 € |
| Ir contra EE. UU. a las 15:45 | −3.829 € | −1.145 € |

- Seguir a EE. UU. a las 15:45 tiene un pequeño beneficio bruto, pero el spread se lo come.

**Conclusión:** con datos públicos de precios, mercados nocturnos y patrones, no hay en el IBEX una ventaja intradía que supere el spread de un CFD. El apalancamiento (3x o 5x) solo multiplica el resultado. Es la misma conclusión que con el SPY.

## 2026-12-06 · Momentum intradía "zona de ruido" + meta-aprendizaje (SPY)

**Base:** estrategia publicada de Zarattini, Aziz y Barbon (2024).

- Bandas = apertura (o cierre de ayer) ± el movimiento medio a esa misma hora en los últimos 14 días.
- Solo se mira a HH:00 y HH:30, a partir de las 10:00 (los primeros 30 min se ignoran).
- Ruptura de la banda: largo o corto. Stop dinámico en la banda o en el VWAP. Se cierra al cierre.
- Con nuestros costes (1 punto de CFD) y 3x: +418 € entre 2020 y 2026, pero 2024–26 en negativo (−144 €). Gana el 37 % de las operaciones y las ganancias vienen de pocos días de tendencia.
- En el IBEX no funciona: −4.099 € entre 2018 y 2026.

**Meta-aprendizaje** (`research/noise_meta.py`):

- Una regresión logística aprende de los aciertos y errores pasados de la estrategia, reentrenada cada mes solo con operaciones anteriores. Usa 16 variables en el momento de la ruptura: hora, σ relativa, cuánto supera la banda, gap, volatilidad, ayer, tendencia de 5 días, VIX, distancia al VWAP, nº de entrada del día, día de la semana, primeros 30 min y movimiento desde la apertura.
- Solo se toma la ruptura si la probabilidad de acierto es ≥ 0,35 (la tasa base es 0,37).
- **Fuga detectada y corregida:** una primera versión usaba el rendimiento del propio día como si fuera el de ayer y daba un Sharpe de 6–7. Al corregirlo:

| Coste | Filtro | 2021–23 | 2024–26 |
|---|---|---|---|
| 1 punto | ninguno | +547 € | −141 € |
| 1 punto | logística 0,30 | +805 € | +69 € |
| 1 punto | logística 0,35 | +586 € | +248 € |
| 1 punto | LightGBM 0,35 | +470 € | +240 € |
| 0,5 puntos (XTB) | logística 0,35 | +836 € | +314 € |

- **Con 1 punto, logística 0,35 y 3x, por año:** 2020 +15 €, 2021 +59, 2022 +343, 2023 +185, 2024 +132, 2025 +88, 2026 +28.
- **Positivo todos los años.** Caída máxima de 132 € y peor semana de −87 €. Semanas en positivo: 40–56 %. Meses en positivo: 42–67 %.

**Conclusión:** es lo único probado que es positivo en todos los años y en el periodo posterior a la publicación. El beneficio es modesto (~0,5 €/día a 3x) y no llega semana a semana: depende de pocos días de tendencia.


## 2026-12-06 · Momentum con 14 años (S&P 500 2012–2026): salidas y memoria del filtro

**Datos:** CFD del S&P 500 de Dukascopy, velas de 5 min del 19/01/2012 al 04/12/2026 (3.739 sesiones), y VIX de CBOE desde 1990. El motor es el mismo que en vivo (`bot/momentum.py`), con un coste proporcional equivalente a 1 punto con el S&P en 6.800.

**El CFD no es un sustituto perfecto del SPY para esta estrategia:** en los días comunes la correlación diaria es de 0,72 y rinde un ~35 % menos. Probablemente se debe al VWAP con volumen de ticks y a la apertura del CFD.

**Ventaja bruta por operación** (sin filtro, sin apalancar):

| Periodo | Antes de costes | Después de costes |
|---|---|---|
| 2012–2019 | +0,013 % | −0,002 % (≈ 0) |
| 2020–2026 | +0,027 % | +0,013 % |

Por nivel de VIX no hay un patrón que se repita en los dos periodos.

**Rejilla de 45 salidas** (`research/exit_grid.py`), cada una con y sin filtro; elegida con 2012–19 y confirmada con 2020–26:

- Variantes probadas: stop dinámico VWAP/banda, solo banda o ninguno; revisión cada 30 o cada 5 min; stop loss fijo a 0, 0,5 o 1 σ; take profit a 0, 1,5 o 3 σ.
- En el CFD, las mejores de 2012–19 llevan **stop loss fijo a 1σ** (Sharpe 0,43–0,50, +6–8 % anual a 5x). La configuración actual pierde en 2012–19 (−3,4 % anual).
- **En el SPY real 2020–26 la configuración actual sigue siendo la mejor:** x4,04, Sharpe 0,99, 7/7 años positivos, caída máx. −19,9 %.
- Las alternativas con stop loss de 1σ quedan en x1,87–3,23, con 2024–26 en negativo, y la de revisar cada 5 min queda en x1,16. **No se cambia ninguna salida.**

**Memoria del filtro con 2012–2020 (1.640 rupturas del CFD):** empeora el SPY 2021–26 (x2,2 frente a x3,94; Sharpe 0,72 frente a 1,04). **No se añade.**

**Conclusión:** el algoritmo en vivo ya es la versión mejor respaldada. Con más historia baja la confianza: en mercados tranquilos como los de 2012–2019 esta estrategia probablemente no habría ganado, o habría perdido poco a poco. Su ventaja aparece en los regímenes con más volatilidad, como el de 2020–2026.
