"""Shared file-level features and explainable review priorities."""

import re
from collections import Counter, defaultdict
from datetime import timedelta

from radon.complexity import cc_visit

HISTORY_LIMIT = 30
CODE_LIMIT = 20
FEATURES = (
    "changes", "churn", "contributor_count", "bug_fix_signals",
    "recent_changes", "co_change_count", "total_lines", "complexity",
)
BUG_FIX = re.compile(
    r"\b(?:bug\s*fix(?:es|ed)?|fix(?:es|ed)?\s+(?:a\s+|the\s+)?"
    r"(?:bug|regression|crash)|fix\([^)]*\):|fix:)",
    re.IGNORECASE,
)


def complexity_details(source, path):
    """Return the maximum cyclomatic complexity and the five hardest Python blocks."""
    if not path.lower().endswith(".py"):
        return None, []
    try:
        blocks = cc_visit(source)
    except (SyntaxError, ValueError, RecursionError):
        return None, []
    ordered = sorted(blocks, key=lambda block: (-block.complexity, block.lineno, block.name))
    return max((block.complexity for block in blocks), default=1), [
        {"name": block.fullname, "line": block.lineno, "complexity": block.complexity}
        for block in ordered[:5]
    ]


def complexity(source, path):
    return complexity_details(source, path)[0]


def summarize_changes(events, as_of, paths=None):
    stats = {}
    partners = defaultdict(Counter)
    for event in events[:HISTORY_LIMIT]:
        files = event["files"]
        eligible = files.keys() if paths is None else files.keys() & paths
        for path in eligible:
            added, removed = files[path]
            row = stats.setdefault(path, {
                "changes": 0, "additions": 0, "deletions": 0,
                "contributors": set(), "bug_fix_signals": 0, "recent_changes": 0,
            })
            row["changes"] += 1
            row["additions"] += added
            row["deletions"] += removed
            if event["author"]:
                row["contributors"].add(event["author"])
            row["bug_fix_signals"] += bool(BUG_FIX.search(event["message"]))
            if as_of - timedelta(days=30) <= event["date"] <= as_of:
                row["recent_changes"] += 1
        # Very wide commits provide little evidence of a close dependency.
        if len(eligible) <= 100:
            for path in eligible:
                partners[path].update(other for other in eligible if other != path)

    for path, row in stats.items():
        row["contributors"] = sorted(row["contributors"])
        row["contributor_count"] = len(row["contributors"])
        row["churn"] = row["additions"] + row["deletions"]
        repeated = sorted(
            ((name, count) for name, count in partners[path].items() if count >= 2),
            key=lambda pair: (-pair[1], pair[0]),
        )
        row["co_change_count"] = repeated[0][1] if repeated else 0
        row["co_changes"] = [{"file": name, "commits": count} for name, count in repeated[:5]]
    return stats


def feature_row(history, code):
    return {
        name: code.get(name) if name in ("total_lines", "complexity") else history.get(name, 0)
        for name in FEATURES
    }


SIGNALS = (
    ("changes", 10, 2, "Frequent modifications", "Review the most recent changes and add regression tests."),
    ("churn", 500, 3, "High code churn", "Review large diffs and test behavior affected by recent rewrites."),
    ("contributor_count", 3, 1, "Multiple contributors", "Ask a maintainer familiar with this file to review upcoming changes."),
    ("bug_fix_signals", 2, 2, "Repeated bug-fix message signals", "Read the related fixes and verify regression coverage."),
    ("recent_changes", 5, 1, "Concentrated recent activity", "Prioritize a review of changes from the last 30 days."),
    ("co_change_count", 3, 1, "Repeated changes with another file", "Add integration tests for files that repeatedly change together."),
    ("total_lines", 400, 1, "Large source file", "Look for independent responsibilities that can be split into smaller modules."),
    ("complexity", 10, 3, "High Python block complexity", "Add tests for the most complex branches and simplify the control flow."),
)


def review_priorities(paths, history, code):
    results = []
    maximum = sum(signal[2] for signal in SIGNALS)
    by_weight = sorted(SIGNALS, key=lambda signal: -signal[2])
    for path in paths:
        stats = history.get(path, {})
        metrics = code.get(path, {})
        if not stats and not metrics:
            continue
        features = feature_row(stats, metrics)
        evidence = [
            {"signal": key, "value": features[key], "reason": reason, "action": action}
            for key, threshold, _, reason, action in by_weight
            if features[key] is not None and features[key] >= threshold
        ]
        flagged = {item["signal"] for item in evidence}
        points = sum(weight for key, _, weight, _, _ in SIGNALS if key in flagged)
        score = round(100 * points / maximum)
        results.append({
            **stats,
            **features,
            "file": path,
            "risk_points": points,
            "risk_score": score,
            "risk_level": "HIGH" if score >= 50 else "MEDIUM" if score >= 22 else "LOW",
            "reasons": [item["reason"] for item in evidence],
            "evidence": evidence,
        })
    return sorted(results, key=lambda item: (-item["risk_score"], -item["churn"], item["file"]))
