import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

TEMP = tempfile.TemporaryDirectory()
os.environ["REPOMIND_DATABASE_URL"] = f"sqlite:///{Path(TEMP.name) / 'test.db'}"

from api import app
from github_api import calculate_code_metrics
from intelligence import complexity_details
from utils import extract_repo_info


class RepoMindTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_url_validation(self):
        self.assertEqual(extract_repo_info(" https://github.com/owner/project.git "), ("owner", "project"))
        for url in (
            "https://github.com.evil/owner/project", "https://github.com/owner/%2F",
            "https://github.com/owner/project/tree/main", "https://github.com/owner/..",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                extract_repo_info(url)

    def test_code_metrics(self):
        source = "# comment\n\ndef run(value):\n    if value:\n        return 1 # inline\n    return 0\n"
        metrics = calculate_code_metrics(source, ".py")
        self.assertEqual(metrics["blank_lines"], 1)
        self.assertEqual(metrics["comment_lines"], 1)
        self.assertEqual(metrics["code_lines"], 4)
        self.assertEqual(complexity_details(source, "demo.py"), (
            2, [{"name": "run", "line": 3, "complexity": 2}],
        ))
        self.assertEqual(complexity_details(source, "demo.js"), (None, []))

    def test_demo_and_explanations(self):
        report = self.client.get("/api/demo").json()
        self.assertTrue(report["demo"])
        self.assertEqual(sum(report["risk_summary"][name + "_risk_files"]
                             for name in ("high", "medium", "low")), len(report["file_risk"]))
        self.assertTrue(report["file_risk"][0]["evidence"])
        self.assertFalse(report["model"]["available"])
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            self.assertEqual(self.client.post("/api/explain", json={"file": "x"}).status_code, 503)
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            with patch("explanations.explain", return_value="Review the recent billing changes.") as explain:
                response = self.client.post("/api/explain", json={"file": report["file_risk"][0]["file"]})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(explain.call_args.args[0]["evidence"])

    def test_live_pipeline_and_history(self):
        repo = {"full_name": "sample/repo", "default_branch": "main",
                "html_url": "https://github.com/sample/repo", "stargazers_count": 1, "forks_count": 0}
        detail = {
            "parents": [{"sha": "base"}],
            "commit": {"message": "fix: wrong return value", "committer": {"date": "2025-01-12T12:00:00Z"}},
            "files": [{"filename": "app.py", "additions": 55, "deletions": 15}],
        }
        base = {
            "parents": [], "commit": {"message": "initial", "committer": {"date": "2025-01-11T12:00:00Z"}},
            "files": [{"filename": "app.py", "additions": 7, "deletions": 0}],
        }
        structure = {"total_files": 1, "source_files": ["app.py"], "source_file_count": 1}
        with (
            patch("api.get_repository", return_value=repo),
            patch("api.get_languages", return_value={"Python": 200}),
            patch("api.get_contributors", return_value=[]),
            patch("api.get_commits", return_value=[{"sha": "tip"}, {"sha": "other"}]),
            patch("api.get_issues", return_value={"issues": [], "pull_requests": [{}]}),
            patch("api.analyze_repository_files", return_value=structure),
            patch("github_api.get_commit_details", side_effect=[detail, base, detail, base]) as commits,
            patch("github_api.get_file_content", return_value="def f():\n    return 1\n") as source,
        ):
            url = "/analyze?github_url=https://github.com/sample/repo"
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, response.text)
            report = response.json()
            self.assertEqual(report["file_analysis"]["app.py"]["churn"], 77)
            self.assertEqual(report["file_analysis"]["app.py"]["bug_fix_signals"], 1)
            self.assertEqual(report["commits"]["detail_sample"], 2)
            self.assertEqual([call.args[-1] for call in commits.call_args_list], ["tip", "base"])
            self.assertEqual(source.call_args.args[-1], "tip")
            self.assertEqual(report["code_metrics"]["app.py"]["complexity"], 1)
            self.assertEqual(report["issues"]["open_pull_requests"], 1)
            second = self.client.get(url).json()
            self.assertNotEqual(report["analysis_id"], second["analysis_id"])
        self.assertEqual(self.client.get(f'/api/history/{report["analysis_id"]}').json(), report)
        self.assertEqual(self.client.get("/api/history").json()[0]["id"], second["analysis_id"])

    def test_failed_analysis(self):
        self.assertEqual(self.client.get("/analyze?github_url=https://example.org/a/b").status_code, 400)
        with patch("api.get_repository", return_value=None):
            self.assertEqual(self.client.get("/analyze?github_url=https://github.com/a/b").status_code, 404)

    def test_experimental_model(self):
        from model import predict

        fixture = Path("training_data/commons_math.joblib")
        if not fixture.exists():
            self.skipTest("The example model is not available.")
        evidence = {"file": "Example.java", "total_lines": 500, "churn": 600, "changes": 12,
                    "contributor_count": 2, "bug_fix_signals": 1, "recent_changes": 6,
                    "co_change_count": 2, "complexity": None}
        rows = [dict(evidence), {**evidence, "file": "example.py"}]
        with patch.dict(os.environ, {"REPOMIND_MODEL_PATH": str(fixture)}):
            status = predict(rows, [])
        self.assertTrue(status["available"])
        self.assertEqual(status["scored_files"], 1)
        self.assertTrue(0 <= rows[0]["ml_score"] <= 1)
        self.assertNotIn("ml_score", rows[1])
        self.assertGreater(status["evaluation"]["test"]["positives"], 0)


if __name__ == "__main__":
    unittest.main()
