"""A 10-year term premium by the method of Adrian, Crump and Moench (2013).

The New York Fed publishes ACM for Treasuries only. The Macro page estimates the
same model on the ECB's AAA curve, so the euro area has a term premium beside
the US one, made the same way. It is a construction, and the page says so.

The method, on monthly zero-coupon yields at maturities of 1 to 120 months:

  1. pricing factors X: the first K principal components of the yields at 3 to
     120 months (demeaned);
  2. a VAR(1) on X: X[t+1] = mu + Phi X[t] + v[t+1], with innovation covariance
     Sigma;
  3. one-month log excess returns of bonds of n = 6, 18, 24, 36, 48, 60, 84 and
     120 months, regressed on a constant, the innovations v[t+1] and X[t]:
     rx = a + beta' v + c' X + e;
  4. the prices of risk from that cross-section:
        lambda0 = (beta beta')^-1 beta (a + 1/2 (B* vec Sigma + sigma2))
        lambda1 = (beta beta')^-1 beta c'
     with B* the rows vec(beta_i beta_i')' and sigma2 the residual variance;
  5. bond loadings by recursion, with the short rate r = delta0 + delta1' X:
        B[n+1]' = B[n]' (Phi - lambda1) - delta1'
        A[n+1]  = A[n] + B[n]' (mu - lambda0) + 1/2 (B[n]' Sigma B[n] + sigma2) - delta0
     and the same with lambda0 = lambda1 = 0 for risk-neutral pricing.

The term premium is the fitted 10-year yield less the risk-neutral one.

Checked against the published series (2026-12-16): run on the Fed's GSW curve
from 1961-06 (the window the New York Fed uses), this code's 10y premium tracks
the New York Fed's ACMTP10 with a correlation of 1.000 over 786 months, and a
near-constant gap: mean -0.175pp, RMSE 0.183pp, largest 0.35pp. The gap is most
likely the short rate (the curve's one-month point here against a bill rate).

The level depends on the estimation window, and that is the model, not this
code: on US data started in 1990 instead of 1961 the same code reads about
0.7pp higher on average. The ECB's AAA curve starts in September 2004, so the
euro-area level is read against that window; its changes are robust.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

K = 5
MATURITIES = np.arange(1, 121)                          # months
RX_MATURITIES = np.array([6, 18, 24, 36, 48, 60, 84, 120])


def svensson(b0: float, b1: float, b2: float, b3: float, t1: float, t2: float,
             years: np.ndarray) -> np.ndarray:
    """Zero-coupon yields (continuously compounded, % a year) of the Svensson
    curve at `years`. Missing b3/t2 is the Nelson-Siegel curve."""
    n = np.asarray(years, float)
    x1 = n / t1
    f1 = (1 - np.exp(-x1)) / x1
    y = b0 + b1 * f1 + b2 * (f1 - np.exp(-x1))
    if np.isfinite(b3) and np.isfinite(t2) and t2 > 0:
        x2 = n / t2
        y = y + b3 * ((1 - np.exp(-x2)) / x2 - np.exp(-x2))
    return y


def curve(params: pd.DataFrame) -> pd.DataFrame:
    """Monthly zero yields, % a year, at 1..120 months, from Svensson parameters
    with columns b0, b1, b2, b3, t1, t2 (one row per month)."""
    yrs = MATURITIES / 12.0
    rows = [svensson(r.b0, r.b1, r.b2, r.b3, r.t1, r.t2, yrs) for r in params.itertuples()]
    return pd.DataFrame(rows, index=params.index, columns=MATURITIES)


def estimate(yields: pd.DataFrame, k: int = K) -> pd.DataFrame:
    """Fitted, risk-neutral and term-premium 10y yields (% a year) by month.

    `yields`: monthly zero yields in % a year, columns 1..120 months, no gaps.
    """
    y = yields[list(MATURITIES)].to_numpy(float) / 100.0
    T = len(y)
    if T < 60:
        raise ValueError(f"term premium: {T} months is too short to estimate")
    logp = -y * (MATURITIES / 12.0)
    rf = y[:, 0] / 12.0
    Yd = y[:, 2:] - y[:, 2:].mean(0)
    _, _, vt = np.linalg.svd(Yd, full_matrices=False)
    X = Yd @ vt[:k].T

    Z = np.column_stack([np.ones(T - 1), X[:-1]])
    coef, *_ = np.linalg.lstsq(Z, X[1:], rcond=None)
    mu, Phi = coef[0], coef[1:].T
    V = X[1:] - Z @ coef
    Sigma = V.T @ V / (T - 1)

    idx = RX_MATURITIES - 1
    rx = logp[1:, idx - 1] - logp[:-1, idx] - rf[:-1, None]
    N = len(RX_MATURITIES)
    R = np.column_stack([np.ones(T - 1), V, X[:-1]])
    B, *_ = np.linalg.lstsq(R, rx, rcond=None)
    a, beta, c = B[0], B[1:1 + k].T, B[1 + k:].T
    E = rx - R @ B
    sigma2 = float(np.sum(E ** 2) / (N * (T - 1)))
    Bstar = np.array([np.outer(b, b).ravel() for b in beta])
    inv = np.linalg.pinv(beta.T @ beta)
    lam0 = inv @ beta.T @ (a + 0.5 * (Bstar @ Sigma.ravel() + sigma2))
    lam1 = inv @ beta.T @ c

    d, *_ = np.linalg.lstsq(np.column_stack([np.ones(T), X]), rf, rcond=None)
    delta0, delta1 = d[0], d[1:]

    def loadings(l0, l1, n_max=120):
        A = np.zeros(n_max + 1)
        Bn = np.zeros((n_max + 1, k))
        for n in range(n_max):
            Bn[n + 1] = Bn[n] @ (Phi - l1) - delta1
            A[n + 1] = A[n] + Bn[n] @ (mu - l0) + 0.5 * (Bn[n] @ Sigma @ Bn[n] + sigma2) - delta0
        return A, Bn

    A, Bq = loadings(lam0, lam1)
    Ar, Br = loadings(np.zeros(k), np.zeros((k, k)))
    n = 120
    fit = -(A[n] + X @ Bq[n]) / n * 1200
    rn = -(Ar[n] + X @ Br[n]) / n * 1200
    return pd.DataFrame({"fitted": fit, "risk_neutral": rn, "term_premium": fit - rn,
                         "observed": yields[120].to_numpy(float)}, index=yields.index)
