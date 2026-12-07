"""Configuración general del simulador SPX (SPY)."""

SYMBOL = "SPY"
DAILY_BUDGET_EUR = 1000.0         # capital inicial (después, cada día opera con lo que acabó el anterior)
BAR_SEC = 300                      # velas de 5 minutos
LEVERAGE = 3.0                     # apalancamiento (3x como UPRO/SPXL; 5x = cambiar este número)
MARGIN_STOP = 0.5                  # cierre forzoso si una operación pierde el 50 % del capital del día
# Coste real de un CFD sobre el S&P 500 (sin comisión; se paga el spread):
# XTB ~0,4–0,6 puntos, eToro ~1 punto por operación completa. Usamos 1 punto (prudente).
# 1 punto del índice ≈ 0,10 $ en SPY → se paga 0,05 $ por SPY al entrar y otros 0,05 $ al salir.
SPREAD_POINTS = 1.0
HALF_SPREAD_SPY = SPREAD_POINTS / 20.0

# --- Cómo aprende y decide (ajustado con validación walk-forward) ---
LABEL_MODE = "barrier"   # "barrier": ¿toca antes +K·ATR o −K·ATR? · "dir": ¿sube o baja a 30 min?
BARRIER_K = 1.5
BARRIER_H = 12           # velas máximas para resolver la barrera (60 min)
COST_EDGE_W = 1.0        # exige más ventaja cuando el coste pesa más frente a la volatilidad

# Horario (minutos respecto a apertura/cierre de la sesión regular)
NO_ENTRY_FIRST_MIN = 5             # no abrir en los primeros 5 min
NO_ENTRY_LAST_MIN = 25             # la estrategia intradía no abre en los últimos 25 min
FLATTEN_LAST_MIN = 20              # y cierra a falta de 20 min (15:40 en Nueva York)

# Estrategia 2: reversión de final de sesión (validada con 15 meses de datos)
EOD_ENABLED = True
EOD_START_MIN = 20                 # entra a falta de 20 min (15:40 NY / 21:40 Madrid)…
EOD_LAST_MIN = 4                   # …si el agente se ejecuta antes de que falten 4 min
EOD_WINDOW = 40                    # se usa si sus últimos 40 días (en la sombra) suman positivo
EOD_MIN_DAYS = 20

# Aprendizaje del modelo de dirección
HORIZON_BARS = 6                   # predice la dirección a 30 minutos vista
MIN_MOVE = 0.0002                  # movimientos < 0,02 % no cuentan (ruido)
ONLINE_LR = 0.02
NIGHTLY_LR = 0.01
L2 = 1e-4
SAMPLES_MAX = 8000                 # memoria de ejemplos etiquetados
RECENCY_HALFLIFE_DAYS = 20         # los ejemplos recientes pesan más

# Búsqueda nocturna de parámetros (prueba y error sobre los últimos días)
SEARCH_DAYS = 15
PARAM_SMOOTHING = 0.4              # cuánto se mueve hacia el mejor candidato cada noche
PARAM_GRID = {
    "thr":       [0.02, 0.035, 0.05, 0.07, 0.09, 0.12, 0.16],
    "sl_atr":    [1.0, 1.5, 2.0, 3.0, 4.0],
    "tp_atr":    [1.5, 2.0, 3.0, 4.0, 6.0],
    "trail_atr": [0.0, 1.5, 2.5, 4.0],
    "exit_thr":  [0.0, 0.04, 1.0],
    "cooldown":  [0, 1, 3],
}
DEFAULT_PARAMS = {
    "thr": 0.05,        # ventaja mínima (prob. - 0,5) para abrir
    "sl_atr": 2.0,      # stop loss en múltiplos de ATR(5 min)
    "tp_atr": 3.0,      # take profit (límite) en múltiplos de ATR
    "trail_atr": 2.5,   # stop dinámico (0 = desactivado)
    "exit_thr": 0.04,   # cerrar si la señal se gira más allá de esto (1 = nunca)
    "cooldown": 1,      # velas de espera tras cerrar
}

WARMUP_TRADING_DAYS = 250          # ~1 año de historia para el calentamiento
WARMUP_CONTEXT_DAYS = 25           # días previos sólo para indicadores diarios
