import re
from urllib.parse import urlparse


def extract_repo_info(github_url):
    parsed = urlparse(github_url.strip())
    match = re.fullmatch(r"/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)/?", parsed.path)
    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com" or not match:
        raise ValueError("Enter a repository URL such as https://github.com/owner/repo.")
    owner, repo = match.groups()
    repo = repo.removesuffix(".git")
    if repo in {"", ".", ".."}:
        raise ValueError("Enter a valid GitHub repository name.")
    return owner, repo
