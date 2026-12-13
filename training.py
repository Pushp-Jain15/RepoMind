"""Build chronological file snapshots and compare two supervised classifiers."""

import argparse
import json
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from github_api import filter_source_files
from intelligence import CODE_LIMIT, FEATURES, HISTORY_LIMIT, complexity, feature_row, summarize_changes
from model import SCHEMA_VERSION

HORIZON = timedelta(days=30)
DAY = timedelta(days=1)


def git(repo, *args):
    output = subprocess.check_output(["git", "-C", str(repo), *args], timeout=120)
    return output.decode("utf-8", errors="surrogateescape")


def changes(repo, sha, parent):
    options = ("--numstat", "-z", "--no-renames", "--no-ext-diff", "--no-textconv")
    if parent:
        data = git(repo, "diff", *options, parent, sha, "--")
    else:
        data = git(repo, "diff-tree", "--root", "--no-commit-id", "-r", *options, sha, "--")
    result = {}
    for record in data.rstrip("\0").split("\0"):
        if record:
            added, removed, path = record.split("\t", 2)
            result[path] = (int(added) if added.isdigit() else 0,
                            int(removed) if removed.isdigit() else 0)
    return result


def build_dataset(repo, review, step_days):
    if git(repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise ValueError("Use a full Git checkout to build training data.")
    if step_days < 1:
        raise ValueError("--step-days must be at least 1.")
    reviewed_from = datetime.fromisoformat(review["reviewed_from"])
    reviewed_through = datetime.fromisoformat(review["reviewed_through"])
    if not reviewed_from.tzinfo or not reviewed_through.tzinfo or reviewed_through <= reviewed_from:
        raise ValueError("Supply an ordered review interval with time-zone-aware ISO timestamps.")

    records = git(repo, "log", "--first-parent", "--reverse", "-z",
                  "--format=%H%x00%cI%x00%ae%x00%B", "HEAD").rstrip("\0").split("\0")
    commits = []
    for offset in range(0, len(records), 4):
        sha, timestamp, author, message = records[offset:offset + 4]
        date = datetime.fromisoformat(timestamp)
        if commits:
            # A child snapshot cannot predate any state already visible in its ancestry.
            date = max(date, commits[-1]["date"])
        parent = commits[-1]["sha"] if commits else None
        commits.append({
            "sha": sha, "date": date, "author": author, "message": message,
            "files": changes(repo, sha, parent),
        })

    fix_shas = set(review["bug_fix_commits"])
    valid = {item["sha"] for item in commits if reviewed_from <= item["date"] <= reviewed_through}
    if not fix_shas or not fix_shas <= valid:
        raise ValueError("Provide full SHAs of reviewed first-parent bug fixes within the review interval.")
    if reviewed_through < reviewed_from + HORIZON:
        raise ValueError("The review interval must cover at least 30 days.")
    # A checkout whose branch stopped changing before the review end is valid
    # when the reviewer has confirmed the full period was checked.
    fixes = [item for item in commits if item["sha"] in fix_shas]
    extensions = review.get("extensions")
    next_date = reviewed_from
    rows = []
    for index, commit in enumerate(commits):
        date = commit["date"]
        last_at_date = index + 1 == len(commits) or date < commits[index + 1]["date"]
        if not last_at_date or date < next_date or date + HORIZON > reviewed_through:
            continue
        sha = commit["sha"]
        cutoff = date + HORIZON
        source_paths = set(filter_source_files(git(repo, "ls-tree", "-r", "-z", "--name-only", sha).rstrip("\0").split("\0")))
        events = list(reversed(commits[max(0, index + 1 - HISTORY_LIMIT):index + 1]))
        history = summarize_changes(events, date, source_paths)
        positive_paths = set().union(*(fix["files"] for fix in fixes if date < fix["date"] <= cutoff))
        sample = sorted(source_paths, key=lambda path: (-history.get(path, {}).get("churn", 0), path))[:CODE_LIMIT]
        for path in sample:
            if extensions and Path(path).suffix.lower() not in extensions:
                continue
            source = git(repo, "show", f"{sha}:{path}")
            if "\0" in source or any(0xDC80 <= ord(char) <= 0xDCFF for char in source):
                continue
            if len(source.encode("utf-8")) >= 1_000_000:
                continue
            metrics = {"total_lines": len(source.splitlines()), "complexity": complexity(source, path)}
            rows.append({
                "snapshot_at": date.isoformat(), "label_until": cutoff.isoformat(),
                "commit": sha, "file": path,
                **feature_row(history.get(path, {}), metrics),
                "label": int(path in positive_paths),
            })
        next_date = date + step_days * DAY
    if not rows:
        raise ValueError("No eligible source snapshots were found in the reviewed interval.")
    return pd.DataFrame(rows)


def scores(estimator, frame):
    features = frame[list(FEATURES)]
    labels = frame["label"]
    classes = estimator.predict(features)
    return {
        "precision": precision_score(labels, classes, zero_division=0),
        "recall": recall_score(labels, classes, zero_division=0),
        "f1": f1_score(labels, classes, zero_division=0),
        "roc_auc": roc_auc_score(labels, estimator.predict_proba(features)[:, 1]),
        "confusion_matrix": confusion_matrix(labels, classes, labels=[0, 1]).tolist(),
        "rows": len(frame), "positives": int(labels.sum()),
        "first_snapshot": frame["snapshot_at"].min().isoformat(),
        "last_snapshot": frame["snapshot_at"].max().isoformat(),
    }


def train(frame):
    frame = frame.copy()
    for field in ("snapshot_at", "label_until"):
        frame[field] = pd.to_datetime(frame[field], format="mixed", utc=True)
    frame[list(FEATURES)] = frame[list(FEATURES)].apply(pd.to_numeric)
    frame["label"] = pd.to_numeric(frame["label"])
    if not set(frame["label"]) <= {0, 1} or frame[["snapshot_at", "label_until"]].isna().any().any():
        raise ValueError("Labels must be binary and snapshot dates must be present.")
    if not ((frame["label_until"] - frame["snapshot_at"]) == HORIZON).all():
        raise ValueError("Outcome windows must be exactly 30 days.")
    times = sorted(frame["snapshot_at"].unique())
    if len(times) < 3:
        raise ValueError("A chronological split requires at least three distinct snapshot times.")
    validation_start = times[int(len(times) * 0.6)]
    test_start = times[int(len(times) * 0.8)]
    folds = (
        frame[frame["label_until"] < validation_start],
        frame[(frame["snapshot_at"] >= validation_start) & (frame["label_until"] < test_start)],
        frame[frame["snapshot_at"] >= test_start],
    )
    if any(fold["label"].nunique() != 2 for fold in folds):
        raise ValueError("Each split needs both labels after the 30-day purge. Review a longer history with more bug fixes.")
    fit, validation, test = folds
    models = {
        "Logistic regression": make_pipeline(
            SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True),
            StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced"),
        ),
        "Random forest": make_pipeline(
            SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True),
            RandomForestClassifier(n_estimators=200, min_samples_leaf=3,
                                   class_weight="balanced", random_state=42, n_jobs=2),
        ),
    }
    comparison = {}
    for name, estimator in models.items():
        estimator.fit(fit[list(FEATURES)], fit["label"])
        comparison[name] = scores(estimator, validation)
    selected = max(comparison, key=lambda name: (comparison[name]["f1"], comparison[name]["roc_auc"]))
    evaluation = {
        "selected_model": selected, "validation": comparison,
        "test": scores(models[selected], test), "training_rows": len(fit),
        "training_positives": int(fit["label"].sum()),
        "purged_rows": len(frame) - sum(len(fold) for fold in folds),
    }
    return {
        "schema_version": SCHEMA_VERSION, "features": FEATURES, "name": selected,
        "estimator": models[selected], "evaluation": evaluation,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    data = sub.add_parser("dataset")
    data.add_argument("--repo", type=Path, required=True)
    data.add_argument("--review", type=Path, required=True)
    data.add_argument("--output", type=Path, required=True)
    data.add_argument("--step-days", type=int, default=14)
    fit = sub.add_parser("train")
    fit.add_argument("--dataset", type=Path, required=True)
    fit.add_argument("--review", type=Path, help="Optional review manifest with model scope metadata.")
    fit.add_argument("--output", type=Path, default=Path("models/repomind.joblib"))
    args = parser.parse_args()
    try:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        if args.action == "dataset":
            frame = build_dataset(args.repo, json.loads(args.review.read_text()), args.step_days)
            frame.to_csv(args.output, index=False)
            print(f"Saved {len(frame)} rows with {int(frame['label'].sum())} positives.")
        else:
            bundle = train(pd.read_csv(args.dataset))
            if args.review:
                review = json.loads(args.review.read_text())
                bundle["scope"] = review.get("label_scope")
                bundle["extensions"] = review.get("extensions")
            temporary = args.output.with_suffix(".tmp")
            joblib.dump(bundle, temporary)
            os.replace(temporary, args.output)
            print(json.dumps(bundle["evaluation"], indent=2))
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Training error: {error}\n")


if __name__ == "__main__":
    main()
