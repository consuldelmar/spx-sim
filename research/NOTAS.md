# Notas de investigación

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
