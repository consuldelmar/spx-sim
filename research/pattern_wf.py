"""Walk-forward del modo predictivo: reentrena cada mes con todo lo anterior y predice el mes siguiente.
Uso: python3 -m research.pattern_wf datos.npz salida.npz [clave=valor ...]
"""
import sys, time
import numpy as np


def params_from(args):
    p = dict(objective="binary", learning_rate=0.03, num_leaves=15, min_data_in_leaf=300,
             feature_fraction=0.7, bagging_fraction=0.8, bagging_freq=1, lambda_l2=5.0,
             n_estimators=300, verbose=-1, seed=7, model="lgbm", window_years=0, start="2021-07",
             every=1, num_threads=1)
    for a in args:
        k, v = a.split("=", 1)
        old = p.get(k)
        p[k] = type(old)(v) if old is not None and not isinstance(old, str) else v
    return p


def fit_predict(Xtr, ytr, Xte, p):
    if p["model"] == "logit":
        from sklearn.linear_model import LogisticRegression
        m = LogisticRegression(C=0.1, max_iter=500)
        m.fit(Xtr, ytr)
        return m.predict_proba(Xte)[:, 1], m
    import lightgbm as lgb
    kw = {k: v for k, v in p.items() if k not in ("model", "window_years", "start", "n_estimators", "every")}
    m = lgb.LGBMClassifier(n_estimators=p["n_estimators"], **kw)
    m.fit(Xtr, ytr)
    return m.predict_proba(Xte)[:, 1], m


def main():
    src, out = sys.argv[1], sys.argv[2]
    p = params_from(sys.argv[3:])
    d = np.load(src)
    X, Y, M, dates = d["X"], d["Y"], d["M"], d["dates"]
    month = np.array([dates[int(i)][:7] for i in M[:, 0]])
    months = sorted(set(month))
    prob = np.full(len(X), np.nan)
    t0 = time.time()
    todo = [m for m in months if m >= p["start"]]
    for k in range(0, len(todo), p["every"]):
        m = todo[k]
        block = todo[k:k + p["every"]]
        tr = (month < m) & (Y >= 0)
        if p["window_years"]:
            y0 = f"{int(m[:4]) - p['window_years']}{m[4:]}"
            tr &= month >= y0
        te = np.isin(month, block)
        prob[te], _ = fit_predict(X[tr], Y[tr], X[te], p)
        print(m, round(time.time() - t0), flush=True)
    np.savez_compressed(out, prob=prob, params=str(p))
    print(out, "seg", round(time.time() - t0))


if __name__ == "__main__":
    main()
