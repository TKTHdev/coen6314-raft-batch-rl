"""Model development and evaluation for "Predicting the best batch size for Raft".

Inputs:  x = (log2 W, log2 B)   W = closed-loop client workers, B = leader batch size
Targets: log10 p99 latency (ms), log10 throughput (writes/s)
Data:    data/runs.csv from build_dataset.py
         dev  = repetitions 1 and 2 (training + validation)
         test = repetition 3 (read once, at the end, by final_test())

Validation: nested, grouped by setting (W, B), so both repetitions of a setting are always
on the same side. Outer loop = leave-one-setting-out (LOSO): estimates the error on a setting
that was never measured. Inner loop = 5-fold GroupKFold on the remaining settings: selects the
hyperparameters. Nothing in the outer held-out setting is used for tuning.

Writes results/*.csv, results/summary.json and figs/*.png.
"""
import json
import os
import time
import warnings

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.exceptions import ConvergenceWarning
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, ConstantKernel, WhiteKernel
from sklearn.linear_model import LinearRegression, LogisticRegression, Ridge
from sklearn.model_selection import GridSearchCV, GroupKFold, LeaveOneGroupOut
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler
from sklearn.tree import DecisionTreeRegressor

warnings.filterwarnings("ignore", category=ConvergenceWarning)
HERE = os.path.dirname(os.path.abspath(__file__))
RES, FIG = os.path.join(HERE, "results"), os.path.join(HERE, "figs")
SLO_MS = 1000.0  # p99 latency target for the classification view
TARGETS = {"p99": "p99_ms", "tput": "tput"}
SEED = 0


def features(df):
    return np.column_stack([np.log2(df.W), np.log2(df.B)])


def load():
    d = pd.read_csv(os.path.join(HERE, "data", "runs.csv"))
    d["setting"] = d.W.astype(str) + "/" + d.B.astype(str)
    return d[d.split == "dev"].reset_index(drop=True), d[d.split == "test"].reset_index(drop=True)


def gp():
    k = (ConstantKernel(1.0, (1e-2, 1e2)) * RBF([2.0, 2.0], (0.3, 50.0))
         + WhiteKernel(1e-3, (1e-5, 1e-1)))
    return GaussianProcessRegressor(k, normalize_y=True, n_restarts_optimizer=5, random_state=SEED)


# name -> (estimator, hyperparameter grid). Empty grid = nothing to tune by CV.
MODELS = {
    "Mean": (DummyRegressor(), {}),
    "Linear": (LinearRegression(), {}),
    "Poly ridge": (make_pipeline(StandardScaler(), PolynomialFeatures(), Ridge()),
                   {"polynomialfeatures__degree": [2, 3],
                    "ridge__alpha": [1e-3, 1e-2, 1e-1, 1.0]}),
    "kNN": (make_pipeline(StandardScaler(), KNeighborsRegressor()),
            {"kneighborsregressor__n_neighbors": [1, 2, 3, 4, 6],
             "kneighborsregressor__weights": ["uniform", "distance"]}),
    "Tree": (DecisionTreeRegressor(random_state=SEED),
             {"max_depth": [2, 3, 4, None], "min_samples_leaf": [1, 2, 4]}),
    "Random forest": (RandomForestRegressor(n_estimators=300, random_state=SEED),
                      {"max_features": [1, 2], "min_samples_leaf": [1, 2, 4]}),
    "Grad. boosting": (GradientBoostingRegressor(random_state=SEED),
                       {"n_estimators": [100, 300], "learning_rate": [0.05, 0.1],
                        "max_depth": [1, 2, 3]}),
    "Gaussian process": (gp(), {}),  # kernel hyperparameters fitted by marginal likelihood
}


def fit_tuned(name, X, y, groups):
    est, grid = MODELS[name]
    if not grid:
        return clone(est).fit(X, y), {}
    n = min(5, len(np.unique(groups)))
    gs = GridSearchCV(clone(est), grid, cv=GroupKFold(n), scoring="neg_mean_squared_error",
                      n_jobs=-1)
    gs.fit(X, y, groups=groups)
    return gs.best_estimator_, gs.best_params_


def metrics(y_log, p_log):
    e = p_log - y_log
    ape = np.abs(10 ** e - 1)
    return {"rmse_log": float(np.sqrt(np.mean(e ** 2))), "mdape": float(np.median(ape) * 100),
            "max_factor": float(10 ** np.max(np.abs(e)))}


def loso(dev):
    """Outer leave-one-setting-out with inner grouped CV. Returns per-run predictions."""
    X, g = features(dev), dev.setting.values
    out, chosen, cost = [], [], {}
    for name in MODELS:
        t0 = time.perf_counter()
        for tkey, col in TARGETS.items():
            y = np.log10(dev[col].values)
            for tr, te in LeaveOneGroupOut().split(X, y, g):
                m, hp = fit_tuned(name, X[tr], y[tr], g[tr])
                p = m.predict(X[te])
                chosen.append({"model": name, "target": tkey, "held_out": g[te][0], **hp})
                for i, pi in zip(te, p):
                    out.append({"model": name, "target": tkey, "setting": g[i], "W": dev.W[i],
                                "B": dev.B[i], "rep": dev.rep[i], "y": y[i], "pred": pi})
        cost[name] = time.perf_counter() - t0
    return pd.DataFrame(out), pd.DataFrame(chosen), cost


def lookup(train, test, col):
    """Predict each test run by the mean log value of the same setting in train."""
    m = train.assign(v=np.log10(train[col])).groupby("setting").v.mean()
    return test.setting.map(m).values


def final_test(dev, test, names):
    """Fit on all dev runs (hyperparameters by grouped CV on dev), predict the test runs once."""
    rows, preds, hps = [], [], {}
    Xd, Xt, g = features(dev), features(test), dev.setting.values
    for tkey, col in TARGETS.items():
        yd, yt = np.log10(dev[col].values), np.log10(test[col].values)
        p = lookup(dev, test, col)
        rows.append({"model": "Lookup (same setting)", "target": tkey, **metrics(yt, p)})
        preds.append(pd.DataFrame({"model": "Lookup (same setting)", "target": tkey,
                                   "W": test.W, "B": test.B, "y": yt, "pred": p}))
        for name in names:
            m, hp = fit_tuned(name, Xd, yd, g)
            hps[f"{name}/{tkey}"] = hp
            p = m.predict(Xt)
            rows.append({"model": name, "target": tkey, **metrics(yt, p)})
            preds.append(pd.DataFrame({"model": name, "target": tkey, "W": test.W, "B": test.B,
                                       "y": yt, "pred": p}))
    return pd.DataFrame(rows), pd.concat(preds), hps


def noise_floor(dev):
    """Error of predicting repetition 2 from repetition 1 of the same setting (log10)."""
    out = {}
    for tkey, col in TARGETS.items():
        p = dev.pivot_table(index="setting", columns="rep", values=col).dropna()
        e = np.log10(p[2]) - np.log10(p[1])
        out[tkey] = metrics(np.zeros(len(e)), e.values)
    return out


def classification(pred, dev, test_pred, test):
    """SLO view: violation = p99 > SLO_MS. Threshold regression output vs. a direct classifier."""
    rows = []
    thr = np.log10(SLO_MS)

    def score(name, split, y, yhat):
        tp = int(np.sum(y & yhat)); tn = int(np.sum(~y & ~yhat))
        fp = int(np.sum(~y & yhat)); fn = int(np.sum(y & ~yhat))
        bacc = 0.5 * (tp / max(tp + fn, 1) + tn / max(tn + fp, 1))
        rows.append({"model": name, "split": split, "acc": (tp + tn) / len(y), "bal_acc": bacc,
                     "tp": tp, "tn": tn, "fp": fp, "fn": fn})

    p = pred[pred.target == "p99"]
    for name, grp in p.groupby("model", sort=False):
        score(name, "dev-LOSO", grp.y.values > thr, grp.pred.values > thr)
    # direct classifier: logistic regression on the same two features, LOSO
    X, y, g = features(dev), (dev.p99_ms.values > SLO_MS), dev.setting.values
    yhat = np.zeros_like(y)
    for tr, te in LeaveOneGroupOut().split(X, y, g):
        if len(np.unique(y[tr])) < 2:
            yhat[te] = y[tr][0]
            continue
        clf = make_pipeline(StandardScaler(), LogisticRegression(C=10.0)).fit(X[tr], y[tr])
        yhat[te] = clf.predict(X[te])
    score("Logistic (direct)", "dev-LOSO", y, yhat)
    tp_ = test_pred[test_pred.target == "p99"]
    for name, grp in tp_.groupby("model", sort=False):
        score(name, "test", grp.y.values > thr, grp.pred.values > thr)
    return pd.DataFrame(rows)


def decision(dev, test, names):
    """At W=1024 pick B. Compare against B=1 (no batching), the TKT-Raft default B=128, and the
    best fixed B measured on dev. Evaluate the chosen B on the test repetition."""
    grid_B = 2 ** np.arange(0, 11)
    Xd, g = features(dev), dev.setting.values
    t = test[test.W == 1024].groupby("B").agg(p99=("p99_ms", "mean"), tput=("tput", "mean"))
    best_test = t.p99.min()
    choices = {"No batching (B=1)": 1, "TKT-Raft default (B=128)": 128}
    dv = dev[dev.W == 1024].groupby("B").p99_ms.apply(lambda s: np.mean(np.log10(s)))
    choices["Best fixed B on dev"] = int(dv.idxmin())
    for name in names:
        m, _ = fit_tuned(name, Xd, np.log10(dev.p99_ms.values), g)
        pr = m.predict(np.column_stack([np.full(len(grid_B), 10.0), np.log2(grid_B)]))
        choices[name] = int(grid_B[np.argmin(pr)])
    rows = []
    for k, b in choices.items():
        rows.append({"method": k, "B": b, "test_p99_ms": float(t.p99[b]),
                     "test_tput": float(t.tput[b]), "regret_pct": float((t.p99[b] / best_test - 1) * 100)})
    return pd.DataFrame(rows), t


def surfaces(dev, names):
    """Predicted log10 p99 over the full W x B grid, for the figure (most of it is unmeasured)."""
    lw, lb = np.linspace(0, 12, 61), np.linspace(0, 10, 51)
    WW, BB = np.meshgrid(lw, lb)
    Xg = np.column_stack([WW.ravel(), BB.ravel()])
    out = {}
    for name in names:
        m, _ = fit_tuned(name, features(dev), np.log10(dev.p99_ms.values), dev.setting.values)
        z = m.predict(Xg)
        sd = m.predict(Xg, return_std=True)[1] if name == "Gaussian process" else None
        out[name] = (z.reshape(WW.shape), None if sd is None else sd.reshape(WW.shape))
    return WW, BB, out


def main():
    os.makedirs(RES, exist_ok=True)
    os.makedirs(FIG, exist_ok=True)
    dev, test = load()
    print(f"dev {len(dev)} runs / {dev.setting.nunique()} settings; test {len(test)} runs")

    pred, chosen, cost = loso(dev)
    pred.to_csv(os.path.join(RES, "loso_predictions.csv"), index=False)
    chosen.to_csv(os.path.join(RES, "loso_hyperparams.csv"), index=False)
    rows = []
    for (name, tkey), grp in pred.groupby(["model", "target"], sort=False):
        rows.append({"model": name, "target": tkey, **metrics(grp.y.values, grp.pred.values)})
    loso_tab = pd.DataFrame(rows)
    loso_tab["cpu_s"] = loso_tab.model.map(cost)
    loso_tab.to_csv(os.path.join(RES, "loso_metrics.csv"), index=False)
    print(loso_tab.round(3).to_string())

    # Pick the models carried to the test set from dev-LOSO only (before touching test).
    piv = loso_tab.pivot(index="model", columns="target", values="rmse_log")
    piv["avg"] = piv.mean(axis=1)
    learned = piv.drop(index=["Mean"]).sort_values("avg")
    carried = list(dict.fromkeys(["Linear"] + list(learned.index[:3])))
    print("carried to test:", carried)

    nf = noise_floor(dev)
    test_tab, test_pred, test_hp = final_test(dev, test, carried)
    test_tab.to_csv(os.path.join(RES, "test_metrics.csv"), index=False)
    test_pred.to_csv(os.path.join(RES, "test_predictions.csv"), index=False)
    print(test_tab.round(3).to_string())

    cls = classification(pred, dev, test_pred, test)
    cls.to_csv(os.path.join(RES, "slo_classification.csv"), index=False)
    print(cls.round(3).to_string())

    dec, ttab = decision(dev, test, carried)
    dec.to_csv(os.path.join(RES, "decision.csv"), index=False)
    print(dec.round(1).to_string())

    json.dump({"n_dev": len(dev), "n_test": len(test), "settings_dev": int(dev.setting.nunique()),
               "noise_floor_rep1_vs_rep2": nf, "carried": carried, "test_hyperparams": test_hp,
               "cpu_s_loso": cost, "slo_ms": SLO_MS,
               "dev_violation_rate": float((dev.p99_ms > SLO_MS).mean())},
              open(os.path.join(RES, "summary.json"), "w"), indent=2, default=str)

    import make_figs
    make_figs.main()


if __name__ == "__main__":
    main()
