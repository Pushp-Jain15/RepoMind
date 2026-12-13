"""Run the RepoMind repository analyzer from the command line."""

import argparse
import json

from fastapi import HTTPException

from api import analyze_repository
from github_api import GitHubError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", help="HTTPS GitHub repository URL")
    parser.add_argument("--json", action="store_true", help="Print the full report as JSON")
    args = parser.parse_args()
    try:
        report = analyze_repository(args.url or input("Enter GitHub repository URL: "))
    except (HTTPException, GitHubError) as error:
        parser.exit(1, f"{getattr(error, 'detail', str(error))}\n")
    if args.json:
        print(json.dumps(report, indent=2))
        return
    repo = report["repository"]
    score = report["health_score"]
    print(f'{repo["full_name"]} on {repo["default_branch"]}')
    print(f'{repo["stars"]} stars · {repo["forks"]} forks · {report["commits"]["analyzed"]} commits listed')
    if score:
        print(f'Health score {score["score"]}/100 ({score["category"]})')
    print(f'Analysis saved as #{report["analysis_id"]}')
    for row in report["file_risk"][:10]:
        print(f'{row["risk_score"]:>3}/100  {row["file"]}  {", ".join(row["reasons"])}')
    for warning in report["warnings"]:
        print(f"Coverage: {warning}")


if __name__ == "__main__":
    main()
