"""Illustrative report for exploring the dashboard without credentials."""

from intelligence import CODE_LIMIT, HISTORY_LIMIT, review_priorities
from metrics import calculate_risk_reason_summary, calculate_risk_summary


def demo_analysis():
    files = {
        "src/billing/invoices.py": (24, 1334, 6, 4, 12, 5, 624, 18),
        "src/auth/session.py": (16, 790, 4, 2, 7, 5, 302, 12),
        "src/billing/tax.py": (11, 503, 3, 1, 6, 3, 244, 9),
        "src/store/orders.py": (7, 312, 3, 1, 5, 2, 382, 11),
        "src/api/routes.py": (8, 252, 2, 0, 4, 0, 270, 7),
        "src/store/catalog.py": (4, 111, 2, 0, 2, 0, 156, 5),
        "web/src/Checkout.tsx": (7, 185, 2, 0, 3, 2, 176, None),
        "web/src/ProductList.tsx": (2, 40, 1, 0, 1, 0, 98, None),
        "tests/test_invoices.py": (6, 213, 2, 0, 5, 3, 211, 4),
        "src/config.py": (2, 14, 1, 0, 0, 0, 47, 2),
    }
    history = {}
    code = {}
    for path, (changes, churn, authors, bugfix, recent, cochange, lines, complexity) in files.items():
        partner = "src/auth/session.py" if path == "src/billing/invoices.py" else "src/billing/invoices.py"
        history[path] = {
            "changes": changes, "churn": churn, "additions": churn - churn // 3,
            "deletions": churn // 3, "contributor_count": authors,
            "bug_fix_signals": bugfix, "recent_changes": recent, "co_change_count": cochange,
            "co_changes": (
                [{"file": partner, "commits": cochange}]
                if cochange else []
            ),
        }
        code[path] = {
            "total_lines": lines, "complexity": complexity, "file_size_kb": round(lines * 38 / 1024, 2),
            "code_lines": lines - lines // 5, "blank_lines": lines // 8,
            "comment_lines": lines // 5 - lines // 8, "code_density": round((lines - lines // 5) / lines * 100, 1),
        }
    risk = review_priorities(files, history, code)
    return {
        "demo": True,
        "repository": {
            "name": "marketplace", "owner": "sample", "full_name": "sample/marketplace",
            "description": "A sample commerce service with billing, account sessions, and inventory.",
            "default_branch": "main", "stars": 284, "forks": 36, "language": "Python",
        },
        "languages": {"Python": 119400, "TypeScript": 42000, "CSS": 15100},
        "contributors": {"total": 12}, "commits": {"analyzed": 128, "detail_sample": 30},
        "issues": {"actual_open_issues": 14, "open_pull_requests": 5},
        "file_structure": {"source_file_count": len(files), "total_files": 16},
        "code_metrics": code, "file_analysis": history, "file_risk": risk,
        "risk_summary": calculate_risk_summary(risk),
        "risk_reason_summary": calculate_risk_reason_summary(risk),
        "health_indicators": {"commit_activity": "MEDIUM", "code_churn": "HIGH", "issue_activity": "LOW"},
        "health_score": {"score": 72, "category": "MODERATE"},
        "coverage": {"code_limit": CODE_LIMIT, "commit_limit": HISTORY_LIMIT},
        "warnings": [], "model": {"available": False},
    }
