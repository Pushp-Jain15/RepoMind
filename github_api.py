import os
import base64
import io
import tokenize
from pathlib import Path
from contextvars import ContextVar
from datetime import datetime, timezone
from urllib.parse import quote

from intelligence import HISTORY_LIMIT, complexity_details, summarize_changes

import requests
from dotenv import load_dotenv


# ---------------------------------------------------------
# Environment configuration
# ---------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")


# ---------------------------------------------------------
# GitHub API headers
# ---------------------------------------------------------

HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28"
}

if GITHUB_TOKEN:
    HEADERS["Authorization"] = f"Bearer {GITHUB_TOKEN}"


github_warnings = ContextVar("github_warnings", default=None)


class GitHubError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def warn(message):
    warnings = github_warnings.get()
    if warnings is not None and message not in warnings:
        warnings.append(message)


def github_get(url, params=None):
    try:
        response = requests.get(url, headers=HEADERS, params=params, timeout=(5, 15))
    except requests.RequestException:
        raise GitHubError(502, "GitHub could not be reached. Please retry.") from None

    if response.ok:
        try:
            return response.json()
        except ValueError:
            raise GitHubError(502, "GitHub returned an unexpected response.") from None
    if response.status_code in (403, 429) and (
        response.headers.get("X-RateLimit-Remaining") == "0"
        or response.status_code == 429 or "Retry-After" in response.headers
    ):
        raise GitHubError(429, "GitHub rate limit reached. Try again after the limit resets or configure GITHUB_TOKEN.")
    if response.status_code in (404, 409):
        return None
    if response.status_code in (401, 403):
        raise GitHubError(502, "GitHub denied access. Check the server's GitHub token and repository permissions.")
    raise GitHubError(502, f"GitHub returned HTTP {response.status_code}.")


# ---------------------------------------------------------
# Repository information
# ---------------------------------------------------------

def get_repository(owner, repo):

    return github_get(
        f"https://api.github.com/repos/{owner}/{repo}"
    )


# ---------------------------------------------------------
# Repository languages
# ---------------------------------------------------------

def get_languages(owner, repo):

    return github_get(
        f"https://api.github.com/repos/{owner}/{repo}/languages"
    )


# ---------------------------------------------------------
# Repository contributors
# ---------------------------------------------------------

def get_contributors(owner, repo):

    return github_get(
        f"https://api.github.com/repos/{owner}/{repo}/contributors",
        params={
            "per_page": 100
        }
    )


# ---------------------------------------------------------
# Repository commits
# ---------------------------------------------------------

def get_commits(owner, repo, ref=None):

    all_commits = []

    page = 1

    while page <= 3:

        url = (
            f"https://api.github.com/repos/"
            f"{owner}/{repo}/commits"
        )

        commits = github_get(
            url,
            params={
                "page": page,
                "per_page": 100,
                **({"sha": ref} if ref else {}),
            }
        )

        if commits is None:
            break

        if not commits:
            break

        all_commits.extend(
            commits
        )

        if len(commits) < 100:
            break
        page += 1

    return all_commits


# ---------------------------------------------------------
# Repository issues and pull requests
# ---------------------------------------------------------

def get_issues(owner, repo):

    """
    Get open GitHub issues.

    GitHub's issues endpoint can also
    return pull requests.
    """

    items = github_get(
        f"https://api.github.com/repos/{owner}/{repo}/issues",
        params={
            "state": "open",
            "per_page": 100
        }
    )

    if items is None:
        warn("GitHub did not return open issues and pull requests.")
        return {
            "issues": [],
            "pull_requests": []
        }

    actual_issues = []

    pull_requests = []

    for item in items:

        if "pull_request" in item:

            pull_requests.append(
                item
            )

        else:

            actual_issues.append(
                item
            )

    return {
        "issues": actual_issues,
        "pull_requests": pull_requests
    }


# ---------------------------------------------------------
# Commit details
# ---------------------------------------------------------

def get_commit_details(
    owner,
    repo,
    sha
):

    return github_get(
        f"https://api.github.com/repos/"
        f"{owner}/{repo}/commits/{sha}"
    )


# ---------------------------------------------------------
# File change analysis
# ---------------------------------------------------------

def analyze_file_changes(owner, repo, commits, as_of=None, paths=None, *, include_count=False):
    events = []
    sha = commits[0]["sha"] if commits else None
    for _ in range(HISTORY_LIMIT):
        if not sha:
            break
        details = get_commit_details(owner, repo, sha)
        if details is None:
            warn("Some commit details were unavailable.")
            break
        parents = details.get("parents", [])
        sha = parents[0]["sha"] if parents else None
        info = details.get("commit", {})
        author = (info.get("author") or {})
        date = (info.get("committer") or {}).get("date") or author.get("date")
        if not date:
            warn("Some commits were missing timestamps.")
            continue
        files = details.get("files", [])
        if len(files) >= 300:
            warn("Very large commits may have incomplete file statistics.")
        events.append({
            "date": datetime.fromisoformat(date.replace("Z", "+00:00")),
            "author": (details.get("author") or {}).get("login") or author.get("name"),
            "message": info.get("message", ""),
            "files": {
                file["filename"]: (file.get("additions", 0), file.get("deletions", 0))
                for file in files if file.get("filename")
            },
        })
    current = as_of or datetime.now(timezone.utc)
    stats = summarize_changes(events, current, paths)
    return (stats, len(events)) if include_count else stats


# ---------------------------------------------------------
# Repository file tree
# ---------------------------------------------------------

def get_repository_tree(
    owner,
    repo,
    branch
):

    """
    Get the complete file tree
    of a GitHub repository.
    """

    url = (
        f"https://api.github.com/repos/"
        f"{owner}/{repo}/git/trees/{quote(branch, safe='')}"
    )

    tree_data = github_get(
        url,
        params={
            "recursive": "1"
        }
    )

    if not tree_data:
        warn("GitHub did not provide a source tree.")
        return []
    if tree_data.get("truncated"):
        warn("GitHub truncated the repository tree.")

    tree = tree_data.get(
        "tree",
        []
    )

    files = []

    for item in tree:

        if item.get("type") == "blob":

            path = item.get(
                "path"
            )

            if path:

                files.append(
                    path
                )

    return files


# ---------------------------------------------------------
# Source-code extensions
# ---------------------------------------------------------

SOURCE_EXTENSIONS = {

    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",

    ".java",
    ".cpp",
    ".c",
    ".h",
    ".hpp",

    ".cs",
    ".go",
    ".rs",

    ".php",
    ".rb",

    ".swift",
    ".kt",
    ".kts",

    ".scala",

    ".html",
    ".css",
    ".scss",
    ".sass",

    ".sql",
    ".r",

    ".vue"
}


# ---------------------------------------------------------
# Ignored file extensions
# ---------------------------------------------------------

IGNORED_EXTENSIONS = {

    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".webp",

    ".mp4",
    ".mp3",
    ".wav",

    ".zip",
    ".rar",
    ".7z",

    ".exe",
    ".dll",
    ".so",

    ".pdf"
}


# ---------------------------------------------------------
# Ignored filenames
# ---------------------------------------------------------

IGNORED_FILENAMES = {

    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",

    "composer.lock",
    "poetry.lock",
    "pipfile.lock"
}


# ---------------------------------------------------------
# Filter source-code files
# ---------------------------------------------------------

def filter_source_files(files):

    """
    Keep source-code files and remove
    binaries, images, lock files, etc.
    """

    source_files = []

    for file_path in files:

        filename = Path(
            file_path
        ).name

        if filename in IGNORED_FILENAMES:

            continue

        extension = (
            Path(file_path)
            .suffix
            .lower()
        )

        if extension in IGNORED_EXTENSIONS:

            continue

        if extension in SOURCE_EXTENSIONS:

            source_files.append(
                file_path
            )

    return sorted(
        source_files
    )


# ---------------------------------------------------------
# Analyze repository file structure
# ---------------------------------------------------------

def analyze_repository_files(
    owner,
    repo,
    branch
):

    """
    Fetch and analyze repository
    file structure.
    """

    all_files = get_repository_tree(
        owner,
        repo,
        branch
    )

    source_files = filter_source_files(
        all_files
    )

    extension_counts = {}

    for file_path in source_files:

        extension = (
            Path(file_path)
            .suffix
            .lower()
        )

        if not extension:
            continue

        extension_counts[
            extension
        ] = (
            extension_counts.get(
                extension,
                0
            ) + 1
        )

    return {

        "total_files": len(
            all_files
        ),

        "source_files": source_files,

        "source_file_count": len(
            source_files
        ),

        "extension_counts": dict(
            sorted(
                extension_counts.items(),
                key=lambda item: item[1],
                reverse=True
            )
        )
    }


# ---------------------------------------------------------
# Get source-code file content
# ---------------------------------------------------------

def get_file_content(
    owner,
    repo,
    file_path,
    branch
):

    """
    Download a single source-code file
    from GitHub.
    """

    url = (
        f"https://api.github.com/repos/"
        f"{owner}/{repo}/contents/{quote(file_path, safe='/')}"
    )

    data = github_get(
        url,
        params={
            "ref": branch
        }
    )

    if not isinstance(data, dict):
        return None

    if data.get("type") != "file":

        return None

    encoded_content = data.get(
        "content"
    )

    if encoded_content is None or data.get("encoding") != "base64":

        return None

    try:

        decoded_content = base64.b64decode(
            encoded_content
        )

        if len(decoded_content) >= 1_000_000 or b"\0" in decoded_content:
            return None

        return decoded_content.decode(
            "utf-8",
            errors="strict"
        )

    except Exception as error:

        print(
            "Could not decode file:",
            file_path,
            error
        )

        return None


# ---------------------------------------------------------
# Calculate code metrics for one file
# ---------------------------------------------------------

def count_python_comments(content):
    comment_lines, code_lines = set(), set()
    ignored = {tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER}
    try:
        for token in tokenize.generate_tokens(io.StringIO(content).readline):
            if token.type == tokenize.COMMENT:
                comment_lines.add(token.start[0])
            elif token.type not in ignored:
                code_lines.update(range(token.start[0], token.end[0] + 1))
    except (tokenize.TokenError, SyntaxError):
        return None
    return len(comment_lines - code_lines)


def count_text_comments(lines, extension):
    """Count standalone comments using common markers for supported source types."""
    if extension in {".html", ".vue"}:
        block_start, block_end = "<!--", "-->"
    elif extension not in {".py", ".rb", ".r"}:
        block_start, block_end = "/*", "*/"
    else:
        block_start, block_end = "", ""
    markers = {
        ".py": ("#",), ".php": ("//", "#"), ".rb": ("#",),
        ".r": ("#",), ".sql": ("--",), ".html": (),
        ".css": (), ".scss": ("//",), ".sass": ("//",), ".vue": ("//",),
    }.get(extension, ("//",))
    count = 0
    in_block = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if in_block or (block_start and stripped.startswith(block_start)):
            start_from = 0 if in_block else len(block_start)
            closing_at = stripped.find(block_end, start_from)
            in_block = closing_at < 0
            if in_block or not stripped[closing_at + len(block_end):].strip():
                count += 1
        elif stripped.startswith(markers):
            count += 1
    return count


def calculate_code_metrics(content, extension=".py"):
    lines = (content or "").splitlines()
    blank = sum(not line.strip() for line in lines)
    comments = count_python_comments(content or "") if extension == ".py" else None
    if comments is None:
        comments = count_text_comments(lines, extension)
    code = len(lines) - blank - comments
    return {
        "total_lines": len(lines),
        "blank_lines": blank,
        "comment_lines": comments,
        "code_lines": code,
        "code_density": round(100 * code / len(lines), 2) if lines else 0,
    }


# ---------------------------------------------------------
# Analyze source-code metrics
# ---------------------------------------------------------

def analyze_code_metrics(
    owner,
    repo,
    source_files,
    branch,
    max_files=30
):

    """
    Calculate code metrics for source files.

    max_files prevents excessive GitHub
    API requests during early development.
    """

    file_metrics = {}

    for file_path in source_files[
        :max_files
    ]:

        content = get_file_content(
            owner,
            repo,
            file_path,
            branch
        )

        if content is None:

            continue

        metrics = calculate_code_metrics(content, Path(file_path).suffix.lower())

        metrics["file_size_bytes"] = (
            len(
                content.encode(
                    "utf-8"
                )
            )
        )

        metrics["file_size_kb"] = round(
            metrics[
                "file_size_bytes"
            ] / 1024,
            2
        )

        metrics["extension"] = (
            Path(file_path)
            .suffix
            .lower()
        )

        metrics["complexity"], metrics["complex_blocks"] = complexity_details(content, file_path)

        file_metrics[file_path] = (
            metrics
        )

    return file_metrics