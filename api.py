from datetime import datetime, timezone
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import explanations
from database import Analysis, Repository, SessionLocal, Snapshot, save_analysis
from demo import demo_analysis
from github_api import (
    GitHubError, analyze_code_metrics, analyze_file_changes, analyze_repository_files,
    get_commits, get_contributors, get_issues, get_languages, get_repository,
    github_warnings, warn,
)
from intelligence import CODE_LIMIT, HISTORY_LIMIT, review_priorities
from metrics import (
    calculate_health_indicators, calculate_health_score, calculate_repository_metrics,
    calculate_risk_reason_summary, calculate_risk_summary,
)
from model import predict
from utils import extract_repo_info

app = FastAPI(title="RepoMind API", version="1.0.0")
DIST = Path(__file__).resolve().parent / "frontend" / "dist"


@app.get("/", include_in_schema=False)
def root():
    index = DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return {"message": "Welcome to RepoMind API", "status": "running"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/api/settings")
def settings():
    return {"ai_enabled": explanations.enabled()}


@app.get("/api/demo")
def demo():
    return demo_analysis()


@app.get("/api/history")
def history(limit: int = Query(default=25, ge=1, le=100)):
    with SessionLocal() as db:
        rows = (
            db.query(Analysis, Repository, Snapshot.analysis_id)
            .join(Repository).outerjoin(Snapshot)
            .order_by(Analysis.id.desc()).limit(limit).all()
        )
        return [{
            "id": entry.id, "repository": f"{repo.owner}/{repo.name}",
            "analyzed_at": entry.analyzed_at.isoformat() + "Z",
            "available": snapshot_id is not None,
        } for entry, repo, snapshot_id in rows]


def load_snapshot(analysis_id):
    with SessionLocal() as db:
        snapshot = db.get(Snapshot, analysis_id)
        if snapshot is None:
            raise HTTPException(404, "Analysis report unavailable.")
        return snapshot.payload


@app.get("/api/history/{analysis_id}")
def history_detail(analysis_id: int):
    return load_snapshot(analysis_id)


class ExplanationRequest(BaseModel):
    analysis_id: int | None = None
    file: str


@app.post("/api/explain")
def explanation(request: ExplanationRequest):
    if not explanations.enabled():
        raise HTTPException(503, "AI explanations require a server-side OPENAI_API_KEY.")
    report = demo_analysis() if request.analysis_id is None else load_snapshot(request.analysis_id)
    row = next((row for row in report["file_risk"] if row["file"] == request.file), None)
    if row is None:
        raise HTTPException(404, "File not found in this report.")
    try:
        return {"text": explanations.explain(row)}
    except explanations.ExplanationError as error:
        raise HTTPException(502, str(error)) from error


@app.get("/analyze")
def analyze_repository(github_url: str = Query(max_length=512)):
    try:
        owner, repo = extract_repo_info(github_url)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error

    warnings = []
    token = github_warnings.set(warnings)
    try:
        return save_analysis(build_report(owner, repo, warnings))
    except GitHubError as error:
        raise HTTPException(error.status, str(error)) from error
    finally:
        github_warnings.reset(token)


def build_report(owner, repo, warnings):
    as_of = datetime.now(timezone.utc)
    data = get_repository(owner, repo)
    if not data:
        raise HTTPException(404, "Repository not found or inaccessible to the configured token.")

    if data.get("private") and os.getenv("REPOMIND_ALLOW_PRIVATE") != "1":
        raise HTTPException(403, "Private repositories are disabled on this server.")

    # Use GitHub's canonical name after a redirect or case-insensitive lookup.
    owner, repo = data["full_name"].split("/", 1)
    branch = data["default_branch"]
    languages = get_languages(owner, repo)
    contributors = get_contributors(owner, repo)
    if languages is None or contributors is None:
        warn("Some repository metadata was unavailable.")
    commits = get_commits(owner, repo)
    issue_data = get_issues(owner, repo)
    issues = len(issue_data["issues"])
    prs = len(issue_data["pull_requests"])
    ref = commits[0]["sha"] if commits else branch
    structure = analyze_repository_files(owner, repo, ref)
    paths = set(structure["source_files"])
    changes, detail_count = analyze_file_changes(owner, repo, commits, as_of, paths, include_count=True)
    sample = sorted(paths, key=lambda path: (-changes.get(path, {}).get("churn", 0), path))
    code = analyze_code_metrics(owner, repo, sample, ref, max_files=CODE_LIMIT)
    if len(code) < min(len(sample), CODE_LIMIT):
        warn("Some sampled files could not be decoded or retrieved.")
    risk = review_priorities(paths, changes, code)
    model_status = predict(risk, warnings)
    metrics = calculate_repository_metrics(data, contributors, commits, changes, open_issues=issues)
    indicators = calculate_health_indicators(metrics)
    return {
        "repository": {
            "name": repo, "owner": owner, "full_name": data["full_name"],
            "url": data["html_url"], "description": data.get("description"),
            "default_branch": branch, "stars": data["stargazers_count"],
            "forks": data["forks_count"], "language": data.get("language"),
        },
        "languages": languages or {},
        "contributors": {"total": len(contributors or []), "data": contributors or []},
        "commits": {"analyzed": len(commits), "detail_sample": detail_count},
        "issues": {"actual_open_issues": issues, "open_pull_requests": prs,
                   "total_items_fetched": issues + prs},
        "file_structure": structure,
        "code_metrics": code,
        "file_analysis": changes,
        "file_risk": risk,
        "risk_summary": calculate_risk_summary(risk),
        "risk_reason_summary": calculate_risk_reason_summary(risk),
        "metrics": metrics,
        "health_indicators": indicators,
        "health_score": calculate_health_score(indicators) if commits or code else None,
        "coverage": {"code_limit": CODE_LIMIT, "commit_limit": HISTORY_LIMIT, "ref": ref},
        "warnings": warnings,
        "model": model_status,
    }


if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
