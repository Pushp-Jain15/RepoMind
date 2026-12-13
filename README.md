# RepoMind

RepoMind analyzes a GitHub repository and shows which files warrant review. The React dashboard combines repository metadata, a repository health heuristic, commit and source metrics, per-file evidence, and suggested tests or refactors. The FastAPI backend saves complete reports in SQLite.

## Run locally

Use Python 3.12. The ZIP includes the built dashboard, so Node.js is optional for running the project.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn api:app --host 127.0.0.1 --port 8765
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`. Open <http://127.0.0.1:8765/> for the dashboard and <http://127.0.0.1:8765/docs> for the REST API. The dashboard opens with a clearly labeled sample report. Paste a public GitHub repository URL and choose **Analyze repository** to build a live report. Use **History** to reopen saved analyses.

Copy `.env.example` to `.env` to set optional configuration.

| Setting | Behavior |
| --- | --- |
| `GITHUB_TOKEN` | Adds authenticated GitHub API access and a higher request quota. Public repositories can be sampled without a token. |
| `OPENAI_API_KEY` | Enables the **Generate explanation** button. RepoMind sends the selected file path, rule-based score, and evidence to the OpenAI Responses API when clicked. |
| `OPENAI_MODEL` | Overrides the default `gpt-4.1-mini` model. |
| `REPOMIND_DATABASE_URL` | Points to a SQLite database. Defaults to `sqlite:///./repomind.db`. |
| `REPOMIND_MODEL_PATH` | Loads a trusted local model artifact. Set it to `training_data/commons_math.joblib` to try the included Java pilot. |
| `REPOMIND_ALLOW_PRIVATE` | Set to `1` only for a private, access-controlled deployment with an authorized GitHub token. Defaults to public repositories. |

The basic explanation and recommendations come from the scoring rules and are available without an AI key. RepoMind stores report metadata and metrics in SQLite. GitHub credentials and source contents are excluded from stored reports.

For terminal use, run `python main.py https://github.com/octocat/Spoon-Knife`. Add `--json` to emit the entire saved report.

## What an analysis covers

- GitHub repository metadata and languages, up to 100 contributors, up to 300 listed commits, and up to 100 open issues and pull requests combined. The dashboard labels sampled counts.
- Up to 30 first-parent commit details for current source files. Churn is additions plus deletions. Co-changes count repeated changes within the same commit. Recent activity uses a 30-day window. Bug-fix message matches are heuristic inputs.
- Up to 20 UTF-8 source files under 1 MB, ordered by sampled churn, at the commit used for the report. Metrics include physical lines, blank lines, standalone comments, code lines, UTF-8 size, and code density as code lines divided by physical lines. Non-Python comment counts use language-specific markers. Radon calculates Python block complexity and identifies the most complex blocks.
- File priorities on a 0–100 rule-based scale, using activity, contributors, churn, possible bug fixes, co-changes, size, and complexity. Files with no measured source or history are excluded from the ranking. Missing complexity is displayed as unavailable.
- A repository health score that summarizes sampled activity and issue load. High activity can reduce the existing heuristic score. Large commits and GitHub tree limits can affect coverage. File history follows paths, so renames can split a file’s history.

## Machine learning

The optional classifier estimates whether a file will appear in a recorded bug-fix commit in the next 30 days. The feature snapshot uses information visible at the commit. Future fixes supply outcomes. The training command splits snapshots chronologically, removes rows whose outcome windows overlap the following split, compares logistic regression and random forest on validation F1, and evaluates the chosen model on a held-out time period.

The included pilot uses historical Java source metrics and Defects4J's curated [Commons Math bug fixes](https://github.com/rjust/defects4j/tree/master/framework/projects/Math). The pinned source revisions and issue references are in `training_data/commons_math_review.json`. Files absent from the recorded fixes serve as proxy negatives. The linked fixes are a subset of actual defects and can also touch tests or supporting files. Only Java files are eligible for this model. The scores are experimental and uncalibrated, and generalization beyond Commons Math has not been established.

| Held-out metric | Logistic regression |
| --- | ---: |
| Precision | 2.0% |
| Recall | 46.2% |
| F1 | 0.039 |
| ROC-AUC | 0.738 |
| Positive rows / all rows | 13 / 1,028 |

The evaluation file contains validation results for both models, held-out dates, sample sizes, and confusion matrices. The pilot stays opt-in given its low precision. Its scores have no effect on the rule-based review priorities.

Reproduce the bundled model from the included 5,052 feature rows and 48 recorded positive outcomes.

```bash
python training.py train \
  --dataset training_data/commons_math.csv \
  --review training_data/commons_math_review.json \
  --output models/repomind.joblib
```

Build a new dataset from a full local checkout of the branch you want to study. The manifest records the ISO timestamps `reviewed_from` and `reviewed_through`, full SHAs in `bug_fix_commits`, and optional `extensions` and `label_scope`. Review bug claims against linked issues, tests, or reproducible fixes. The training workflow needs examples of both outcomes in all three time periods after applying the 30-day purge.

```bash
python training.py dataset --repo /path/to/full-checkout \
  --review /path/to/review.json --output snapshots.csv --step-days 7
python training.py train --dataset snapshots.csv --review /path/to/review.json
```

Use `training_data/commons_math_review.json` as the manifest and check out its `repository_revision` to regenerate the bundled CSV. The model artifact uses joblib. Load artifacts you train yourself or receive from a trusted source.

## Develop and verify

Run FastAPI on port 8765. For live React editing, use Node.js 22.12 or later.

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
```

Vite proxies API requests to FastAPI. To update the production dashboard, run `npm --prefix frontend run build` and restart FastAPI if this is the first build. Run the backend tests with:

```bash
python -m pip install "httpx>=0.28,<1"
python -m unittest discover -s tests -v
```

## Deploy with Docker

```bash
docker build -t repomind .
docker volume create repomind-data
docker run --rm -p 127.0.0.1:8765:8765 \
  --mount source=repomind-data,target=/data repomind
```

Supply optional credentials through your deployment environment using `-e GITHUB_TOKEN` and `-e OPENAI_API_KEY` when they are set in your shell. The default app is intended for local or private use. For a hosted instance shared by a team, use authentication, HTTPS, and request limits at the reverse proxy. Users of an instance share its saved analysis history.
