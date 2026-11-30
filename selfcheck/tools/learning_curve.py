#!/usr/bin/env python3
"""Learning-curve and generalisation experiments for chart-difficulty models.

Answers three questions with numbers rather than intuition:

1. **How much data is enough?**  Sweep the training-set size and watch the
   validation MAE. The curve flattens well before the full corpus is used,
   so "more charts" stops paying at a measurable point.
2. **Does the corpus leak?**  Cross-validate three ways -- random k-fold,
   grouped by mapper, grouped by underlying song. If the three agree, the
   features are physical rather than fingerprinting the chart.
3. **Where is the accuracy ceiling?**  Compare linear / quadratic / k-NN models
   against the published algorithms' MAE.

Depends only on numpy -- no sklearn, no torch.

Usage
-----
    PYTHONPATH=. python3 selfcheck/tools/learning_curve.py \
        --features /tmp/features.json

    # only the leak comparison
    PYTHONPATH=. python3 selfcheck/tools/learning_curve.py --mode groups
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

#: Features that are heavy-tailed; log1p makes them roughly linear in the target.
LOG_FEATURES = frozenset({
    "n", "dur", "nps", "nps_max", "nps_p99", "col_sd",
    "jack_p10", "jack_med", "gap_p5", "gap_p25", "gap_med",
    "ln_len_med", "ln_len_max",
})

SKIP_KEYS = frozenset({"file", "expected", "pattern", "orig_path"})

LAMBDAS = (0.1, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0)


# --------------------------------------------------------------------------
# data
# --------------------------------------------------------------------------

def load(features_path: Path):
    data = json.loads(features_path.read_text(encoding="utf-8"))
    keys = [k for k in data[0] if k not in SKIP_KEYS]
    X = np.array([[d[k] for k in keys] for d in data], dtype=np.float64)
    y = np.array([d["expected"] for d in data], dtype=np.float64)
    paths = [d.get("orig_path") or d.get("file", "") for d in data]
    return X, y, keys, paths


def mapper_of(path: str) -> str:
    """Parenthesised author tag from the chart name, or UNKNOWN."""
    name = path.split("/")[-1].replace(".osu", "")
    m = re.search(r"\(([^)]+)\)", name)
    return m.group(1) if m else "UNKNOWN"


def base_title_of(path: str) -> str:
    """Song identity with mapper / difficulty / rate stripped.

    Used to group the same song's difficulties and rate variants together, so
    a grouped split never puts one song on both sides of the fence.
    """
    name = path.split("/")[-1].replace(".osu", "")
    name = re.sub(r"\([^)]*\)", "", name)
    name = re.sub(r"\[[^]]*\]", "", name)
    name = re.sub(r"x[0-9.]+$", "", name)
    return " ".join(name.split()).lower()


def standardise(X: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    scaled = X.copy()
    for j in range(scaled.shape[1]):
        scaled[:, j] = np.log1p(np.maximum(scaled[:, j], 0.0)) if False else scaled[:, j]
    mu = scaled.mean(0)
    sd = scaled.std(0)
    sd[sd < 1e-9] = 1.0
    return (scaled - mu) / sd, mu, sd


def apply_log(X: np.ndarray, keys: list[str]) -> np.ndarray:
    out = X.copy()
    for j, k in enumerate(keys):
        if k in LOG_FEATURES:
            out[:, j] = np.log1p(np.maximum(X[:, j], 0.0))
    return out


# --------------------------------------------------------------------------
# models
# --------------------------------------------------------------------------

def ridge_fit(X: np.ndarray, y: np.ndarray, lam: float) -> np.ndarray:
    d = X.shape[1]
    return np.linalg.solve(X.T @ X + lam * np.eye(d), X.T @ y)


def poly2(X: np.ndarray) -> np.ndarray:
    """All pairwise products plus the linear terms."""
    n, d = X.shape
    cols = [X]
    for i in range(d):
        for j in range(i, d):
            cols.append((X[:, i] * X[:, j])[:, None])
    return np.hstack(cols)


def mae(pred: np.ndarray, truth: np.ndarray) -> float:
    return float(np.mean(np.abs(pred - truth)))


# --------------------------------------------------------------------------
# splits
# --------------------------------------------------------------------------

def random_folds(n: int, k: int, seed: int):
    idx = np.random.RandomState(seed).permutation(n)
    return [(np.setdiff1d(idx, idx[i::k]), idx[i::k]) for i in range(k)]


def group_folds(groups, k: int, seed: int):
    """Split so that every group lands entirely on one side."""
    uniq = list(dict.fromkeys(groups))
    order = np.random.RandomState(seed).permutation(len(uniq))
    buckets = [[] for _ in range(k)]
    for slot, gi in enumerate(order):
        buckets[slot % k].append(uniq[gi])
    folds = []
    for bucket in buckets:
        members = set(bucket)
        test = np.array([i for i, g in enumerate(groups) if g in members])
        train = np.setdiff1d(np.arange(len(groups)), test)
        folds.append((train, test))
    return folds


def inner_select_lambda(X, y, tr, seed: int) -> float:
    """Pick the ridge penalty by 3-fold CV inside one training split."""
    best_lam, best = LAMBDAS[0], float("inf")
    for lam in LAMBDAS:
        preds, truths = [], []
        for itr, ite in random_folds(len(tr), 3, seed + 7):
            w = ridge_fit(X[tr[itr]], y[tr[itr]], lam)
            preds.append(X[tr[ite]] @ w)
            truths.append(y[tr[ite]])
        score = mae(np.concatenate(preds), np.concatenate(truths))
        if score < best:
            best, best_lam = score, lam
    return best_lam


# --------------------------------------------------------------------------
# experiments
# --------------------------------------------------------------------------

def experiment_groups(X, y, paths, transform, label):
    """Random vs mapper-grouped vs song-grouped CV."""
    print(f"\n=== leakage check ({label}) ===")
    Xt = transform(X)
    ybar = y.mean()
    yc = y - ybar

    results = {}
    for tag, groups in (
        ("random", None),
        ("by mapper", [mapper_of(p) for p in paths]),
        ("by song", [base_title_of(p) for p in paths]),
    ):
        maes = []
        for seed in range(3):
            folds = random_folds(len(y), 5, seed) if groups is None else group_folds(groups, 5, seed)
            fold_maes = []
            for tr, te in folds:
                lam = inner_select_lambda(Xt, yc, tr, seed)
                w = ridge_fit(Xt[tr], yc[tr], lam)
                fold_maes.append(mae(Xt[te] @ w + ybar, y[te]))
            maes.append(float(np.mean(fold_maes)))
        results[tag] = (float(np.mean(maes)), float(np.std(maes)))
        print(f"  {tag:10s} MAE {results[tag][0]:.4f} +- {results[tag][1]:.4f}")

    spread = results["by song"][0] - results["random"][0]
    print(f"  random -> by-song gap: {spread:+.4f} "
          f"({'negligible: features are physical' if abs(spread) < 0.03 else 'NOTICEABLE: check for leakage'})")
    return results


def experiment_curve(X, y, paths, transform, label, sizes):
    """Validation MAE against training-set size, split by song."""
    print(f"\n=== learning curve ({label}, grouped by song) ===")
    print(f"{'train n':>8s} {'MAE':>8s} {'gain':>9s}")
    Xt = transform(X)
    ybar = y.mean()
    yc = y - ybar
    groups = [base_title_of(p) for p in paths]

    rows, prev = [], None
    for n_train in sizes:
        seed_maes = []
        for seed in range(3):
            fold_maes = []
            for tr, te in group_folds(groups, 5, seed):
                if len(tr) > n_train:
                    tr = np.random.RandomState(seed + 100).choice(tr, n_train, replace=False)
                lam = inner_select_lambda(Xt, yc, tr, seed)
                w = ridge_fit(Xt[tr], yc[tr], lam)
                fold_maes.append(mae(Xt[te] @ w + ybar, y[te]))
            seed_maes.append(float(np.mean(fold_maes)))
        m = float(np.mean(seed_maes))
        gain = "" if prev is None else f"{(m - prev) * 1000:+7.1f}%o"
        print(f"{n_train:8d} {m:8.4f} {gain:>9s}")
        rows.append((n_train, m))
        prev = m
    return rows


def experiment_capacity(X, y, paths, keys):
    """Linear vs quadratic vs k-NN, to locate the feature ceiling."""
    print("\n=== model capacity (random 5-fold) ===")
    Xl = standardise(apply_log(X, keys))[0]
    Xq = poly2(Xl)
    ybar = y.mean()
    yc = y - ybar

    def cv_mae(fit_predict):
        maes = []
        for seed in range(3):
            for tr, te in random_folds(len(y), 5, seed):
                maes.append(mae(fit_predict(tr, te), y[te]))
        return float(np.mean(maes))

    def ridge_pred(Xm, lam):
        def run(tr, te):
            w = ridge_fit(Xm[tr], yc[tr], lam)
            return Xm[te] @ w + ybar
        return run

    best_lin = min((cv_mae(ridge_pred(Xl, lam)), lam) for lam in LAMBDAS)
    print(f"  ridge, linear     : MAE {best_lin[0]:.4f}  (lambda={best_lin[1]})")

    big = (1.0, 10.0, 30.0, 100.0, 300.0, 1000.0, 3000.0)
    best_quad = min((cv_mae(ridge_pred(Xq, lam)), lam) for lam in big)
    print(f"  ridge, quadratic  : MAE {best_quad[0]:.4f}  (lambda={best_quad[1]}, {Xq.shape[1]} dims)")

    def knn(k):
        def run(tr, te):
            d2 = ((Xl[te][:, None, :] - Xl[tr][None, :, :]) ** 2).sum(-1)
            nn = np.argpartition(d2, k, axis=1)[:, :k]
            return y[tr][nn].mean(1)
        return run

    for k in (5, 10, 20):
        print(f"  k-NN (k={k:2d})       : MAE {cv_mae(knn(k)):.4f}")

    return best_lin[0], best_quad[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Learning-curve / generalisation experiments.")
    ap.add_argument("--features", default="/tmp/features.json")
    ap.add_argument("--mode", choices=["all", "groups", "curve", "capacity"], default="all")
    ap.add_argument("--model", choices=["linear", "quadratic"], default="quadratic",
                    help="model used for the learning curve")
    args = ap.parse_args(argv)

    features_path = Path(args.features)
    if not features_path.exists():
        print(f"error: features not found: {features_path}", file=sys.stderr)
        print("hint: run selfcheck/tools/extract_chart_features.py first", file=sys.stderr)
        return 2

    X, y, keys, paths = load(features_path)
    print(f"charts {len(y)}   features {len(keys)}")
    print(f"groups: {len(set(base_title_of(p) for p in paths))} songs, "
          f"{len(set(mapper_of(p) for p in paths))} mappers")

    linear = lambda M: standardise(apply_log(M, keys))[0]          # noqa: E731
    quadratic = lambda M: poly2(standardise(apply_log(M, keys))[0])  # noqa: E731
    curve_transform = quadratic if args.model == "quadratic" else linear

    if args.mode in ("all", "capacity"):
        experiment_capacity(X, y, paths, keys)
    if args.mode in ("all", "groups"):
        experiment_groups(X, y, paths, linear, "linear")
    if args.mode in ("all", "curve"):
        experiment_curve(X, y, paths, curve_transform,
                         f"{args.model}", (100, 200, 300, 400, 500, 600, 700, len(y)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
