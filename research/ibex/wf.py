"""Walk-forward genérico: reentrena cada mes con todo lo anterior y predice el mes siguiente."""
import numpy as np
import pandas as pd

DEV = ("2019-01", "2024-01")
TEST = ("2024-01", "2099-01")


def make_model(kind, **kw):
    if kind == "logit":
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        from sklearn.linear_model import LogisticRegression
        return make_pipeline(StandardScaler(), LogisticRegression(C=kw.get("C", 0.05), max_iter=1000))
    if kind == "lgbm":
        import lightgbm as lgb
        return lgb.LGBMClassifier(n_estimators=kw.get("n", 150), learning_rate=0.03, num_leaves=kw.get("leaves", 7),
                                  min_child_samples=kw.get("min_leaf", 50), subsample=0.8, subsample_freq=1,
                                  colsample_bytree=0.7, reg_lambda=5.0, verbose=-1, random_state=7)
    if kind == "et":
        from sklearn.ensemble import ExtraTreesClassifier
        return ExtraTreesClassifier(n_estimators=300, min_samples_leaf=kw.get("min_leaf", 40), max_features=0.5,
                                    n_jobs=2, random_state=7)
    if kind == "rf":
        from sklearn.ensemble import RandomForestClassifier
        return RandomForestClassifier(n_estimators=300, min_samples_leaf=kw.get("min_leaf", 40), max_features=0.5,
                                      n_jobs=2, random_state=7)
    raise ValueError(kind)


def walk_forward(X, y, months, kind, start="2019-01", sample_weight=None, **kw):
    """X: array, y: 0/1 (o -1 = sin etiqueta), months: array 'AAAA-MM'. Devuelve prob fuera de muestra."""
    prob = np.full(len(X), np.nan)
    X = np.nan_to_num(np.asarray(X, dtype=float))
    for m in sorted(set(months)):
        if m < start:
            continue
        tr = (months < m) & (y >= 0)
        te = months == m
        if tr.sum() < 100 or te.sum() == 0:
            continue
        mdl = make_model(kind, **kw)
        if sample_weight is not None and kind != "logit":
            mdl.fit(X[tr], y[tr], sample_weight=sample_weight[tr])
        else:
            mdl.fit(X[tr], y[tr])
        prob[te] = mdl.predict_proba(X[te])[:, 1]
    return prob


def auc(y, p):
    from sklearn.metrics import roc_auc_score
    return roc_auc_score(y, p)


def stats_daily(pnl):
    v = np.asarray(pnl, dtype=float)
    cum = np.cumsum(v)
    dd = (np.maximum.accumulate(cum) - cum).max() if len(v) else 0
    return {"dias": len(v), "total": round(v.sum(), 1), "media": round(v.mean(), 2) if len(v) else 0,
            "sharpe": round(v.mean() / v.std() * np.sqrt(252), 2) if len(v) and v.std() > 0 else 0,
            "dd": round(dd, 1), "dias+%": round(100 * (v > 0).mean(), 1) if len(v) else 0}
