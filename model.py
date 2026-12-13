"""Serve a locally trained, trusted RepoMind model artifact."""

import logging
import os
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from intelligence import FEATURES

LOGGER = logging.getLogger(__name__)
SCHEMA_VERSION = 1


@lru_cache(maxsize=2)
def load_model(path, _mtime_ns):
    bundle = joblib.load(path)
    if bundle["schema_version"] != SCHEMA_VERSION or tuple(bundle["features"]) != FEATURES:
        raise ValueError("Model feature schema mismatch.")
    return bundle


def predict(rows, warnings):
    path = Path(os.getenv("REPOMIND_MODEL_PATH", "models/repomind.joblib"))
    if not path.is_file():
        return {"available": False}
    # A limited or incomplete history should not be interpreted as negative evidence.
    if any("commit" in warning.lower() or "tree" in warning.lower() for warning in warnings):
        return {"available": False, "reason": "Incomplete repository history or source tree."}
    try:
        bundle = load_model(path, path.stat().st_mtime_ns)
        suffixes = bundle.get("extensions")
        eligible = [
            row for row in rows if row["total_lines"] is not None
            and (not suffixes or Path(row["file"]).suffix.lower() in suffixes)
        ]
        if eligible:
            frame = pd.DataFrame([{name: row[name] for name in FEATURES} for row in eligible],
                                 columns=FEATURES, dtype=float)
            scores = bundle["estimator"].predict_proba(frame)[:, 1]
            for row, score in zip(eligible, scores):
                row["ml_score"] = round(float(score), 4)
    except Exception:
        LOGGER.exception("Unable to load or apply the configured RepoMind model")
        warnings.append("The configured model could not be applied.")
        return {"available": False}
    return {
        "available": True, "name": bundle["name"],
        "evaluation": bundle["evaluation"], "scored_files": len(eligible),
        "scope": bundle.get("scope"),
        "target": "File touched by a reviewed bug-fix commit in the next 30 days",
    }
