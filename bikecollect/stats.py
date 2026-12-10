"""Confirmatory spatial error model, model checks D1-D3, per-city Moran's I with Holm (proposal section 3, addendum A2)."""
import numpy as np
from esda.moran import Moran
from libpysal.weights import W
from scipy import stats as sps
from spreg import ML_Error, OLS
from statsmodels.stats.diagnostic import het_breuschpagan
from statsmodels.stats.multitest import multipletests

from . import config as C


def queen_weights(n_side=8, cities=2):
    """Block-diagonal, row-standardised queen contiguity; cells of different cities are never neighbours."""
    neighbors = {}
    for c in range(cities):
        base = c * n_side * n_side
        for r in range(n_side):
            for k in range(n_side):
                neighbors[base + r * n_side + k] = [
                    base + rr * n_side + kk
                    for rr in range(max(0, r - 1), min(n_side, r + 2))
                    for kk in range(max(0, k - 1), min(n_side, k + 2)) if (rr, kk) != (r, k)]
    w = W(neighbors)
    w.transform = "r"
    return w


def moran_upper(values, w, permutations=C.PERMUTATIONS, seed=C.SEED):
    """Global Moran's I with an upper-tail permutation p = (1 + #{I* >= I}) / (permutations + 1)."""
    values = np.asarray(values, float)
    if np.ptp(values) == 0:
        return {"I": None, "p": None, "note": "undefined: constant values"}
    np.random.seed(seed)
    m = Moran(values, w, permutations=permutations)
    return {"I": float(m.I), "p": float((1 + np.sum(m.sim >= m.I)) / (permutations + 1)), "permutations": permutations}


def _fit_error(y, city, w, method):
    m = ML_Error(y.reshape(-1, 1), city.reshape(-1, 1), w, method=method)
    se = np.asarray(m.std_err, float).ravel()
    beta, lam = float(m.betas[1][0]), float(m.lam)
    return {"beta_city": beta, "se": float(se[1]), "z": float(m.z_stat[1][0]), "p": float(m.z_stat[1][1]),
            "ci95": [beta - 1.96 * float(se[1]), beta + 1.96 * float(se[1])], "lambda": lam,
            "loglik": float(m.logll), "e_filtered": np.asarray(m.e_filtered, float).ravel(), "method": method}


def _close(a, b):
    return abs(a - b) <= (0.001 if min(abs(a), abs(b)) < 1e-3 else 0.01 * max(abs(a), abs(b)))


def spatial_error_analysis(density_a, density_c, w=None):
    """Descriptive OLS baseline, ML spatial error model with checks D1-D3, and the decision route."""
    y = np.concatenate([density_a, density_c]).astype(float)
    city = np.r_[np.zeros(len(density_a)), np.ones(len(density_c))]
    w = w or queen_weights(int(round(len(density_a) ** 0.5)))
    ols = OLS(y.reshape(-1, 1), city.reshape(-1, 1))
    ols_moran = moran_upper(np.asarray(ols.u, float).ravel(), w)
    ols_out = {"beta_city": float(ols.betas[1][0]), "se": float(ols.std_err[1]), "p": float(ols.t_stat[1][1]),
               "residual_moran_I": ols_moran["I"], "residual_moran_p": ols_moran["p"]}
    out = {"n": len(y), "ols_baseline": ols_out}
    try:
        full, ord_ = _fit_error(y, city, w, "full"), _fit_error(y, city, w, "ord")
    except Exception as e:  # numerical failure counts as a failed D1
        out.update(d1={"passed": False, "reason": f"model did not fit: {type(e).__name__}"}, confirmatory=False)
        return out
    e = full["e_filtered"]
    d1 = bool(np.isfinite(full["loglik"]) and -0.99 < full["lambda"] < 0.99
              and _close(full["beta_city"], ord_["beta_city"]) and _close(full["lambda"], ord_["lambda"]))
    bp = het_breuschpagan(e, np.column_stack([np.ones(len(e)), city]))
    v_a, v_c = e[city == 0].var(ddof=1), e[city == 1].var(ddof=1)
    d2 = bool(bp[1] >= 0.05)
    mor = moran_upper(e, w)
    d3 = bool(mor["p"] is not None and mor["p"] >= 0.05)
    jb = sps.jarque_bera(e)
    out.update(
        sem={k: v for k, v in full.items() if k != "e_filtered"},
        d1={"passed": d1, "full_vs_ord": {"beta_city": [full["beta_city"], ord_["beta_city"]],
                                           "lambda": [full["lambda"], ord_["lambda"]]}},
        d2={"passed": d2, "koenker_bp_p": float(bp[1]), "variance_ratio_c_over_a": float(v_c / v_a)},
        d3={"passed": d3, "moran_filtered": mor},
        jarque_bera={"statistic": float(jb.statistic), "p": float(jb.pvalue), "note": "diagnostic only"},
        confirmatory=bool(d1 and d2 and d3))
    out["decision"] = ("beta_city, 95% CI and p reported as the confirmatory result" if out["confirmatory"] else
                       "no confirmatory p-value; failed: " + ", ".join(k.upper() for k in ("d1", "d2", "d3") if not out[k]["passed"])
                       + "; difference reported descriptively")
    return out


def per_city_moran(density_a, density_c, w_city):
    """Secondary question: Moran's I per city with Holm correction over the two tests."""
    res = {"Amsterdam": moran_upper(density_a, w_city), "Copenhagen": moran_upper(density_c, w_city)}
    ps = [res[c]["p"] for c in res]
    if all(p is not None for p in ps):
        holm = multipletests(ps, alpha=0.05, method="holm")[1]
        for c, hp in zip(res, holm):
            res[c]["p_holm"] = float(hp)
    return res
