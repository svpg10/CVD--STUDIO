"""Film-thickness uniformity metrics (area-weighted over axisymmetric wafers).

WIWNU (within-wafer non-uniformity):
  cv   = sigma_w / mean_w                      (area-weighted std / mean, %)
  range = (max - min) / (2 mean)               (%)
WTWNU (wafer-to-wafer): same two definitions applied to the per-wafer area-weighted mean thicknesses.
Edge exclusion removes the outer annulus r > R - exclusion from all statistics.
"""
from __future__ import annotations

import numpy as np


def _weights(r, R, exclusion):
    m = r <= (R - exclusion)
    w = np.where(m, r, 0.0)
    return m, w / w.sum()


def wafer_stats(r, thickness, R: float, edge_exclusion: float = 0.0) -> dict:
    r = np.asarray(r, dtype=float)
    t = np.asarray(thickness, dtype=float)
    m, w = _weights(r, R, edge_exclusion)
    mean = float(np.sum(w * t))
    var = float(np.sum(w * (t - mean) ** 2))
    tmin, tmax = float(t[m].min()), float(t[m].max())
    return {
        "mean": mean, "std": var ** 0.5, "min": tmin, "max": tmax,
        "cv_pct": 100.0 * var ** 0.5 / mean if mean > 0 else float("nan"),
        "range_pct": 100.0 * (tmax - tmin) / (2.0 * mean) if mean > 0 else float("nan"),
    }


def wafer_to_wafer(means) -> dict:
    a = np.asarray(means, dtype=float)
    mean = float(a.mean())
    std = float(a.std())   # population std over the wafers in the batch
    return {
        "mean": mean, "std": std, "min": float(a.min()), "max": float(a.max()),
        "cv_pct": 100.0 * std / mean if mean > 0 else float("nan"),
        "range_pct": 100.0 * (a.max() - a.min()) / (2.0 * mean) if mean > 0 else float("nan"),
    }


def total_cv(r, thickness_matrix, R: float, edge_exclusion: float = 0.0) -> float:
    """CV over every area-weighted point of every wafer (within + between wafer)."""
    T = np.asarray(thickness_matrix, dtype=float)
    m, w = _weights(np.asarray(r, dtype=float), R, edge_exclusion)
    mean = float(np.mean(T @ w))
    var = float(np.mean(((T - mean) ** 2) @ w))
    return 100.0 * var ** 0.5 / mean if mean > 0 else float("nan")
