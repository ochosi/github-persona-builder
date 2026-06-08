#!/usr/bin/env python3
"""Interactive setup wizard for GitHub Persona Builder.

Walks the user through selecting an organization, discovering top
contributors, and configuring collection parameters.  Writes a JSON
config file that collect_contributions.py can consume via --config.
"""

import getpass
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from github import Auth, Github, GithubException


# ---------- rate limiting (mirrors collect_contributions.py) ----------


class _RateLimiter:
    """Thread-safe sliding-window rate limiter."""

    def __init__(self, max_calls: int, window_seconds: float, label: str = "api"):
        self._max = max_calls
        self._window = window_seconds
        self._label = label
        self._timestamps: list[float] = []
        self._lock = threading.Lock()

    def acquire(self):
        with self._lock:
            now = time.time()
            self._timestamps = [
                t for t in self._timestamps if t >= now - self._window
            ]
            if len(self._timestamps) >= self._max:
                wait = self._window - (now - self._timestamps[0]) + 0.5
                if wait > 0:
                    print(
                        f"  [rate-limit] {self._label} throttle, "
                        f"sleeping {wait:.1f}s",
                        flush=True,
                    )
                    time.sleep(wait)
            self._timestamps.append(time.time())


_core_limiter = _RateLimiter(max_calls=500, window_seconds=60, label="core")


def _with_retry(fn, *args, max_retries: int = 3, **kwargs):
    """Call *fn* with automatic retry on transient / rate-limit errors."""
    for attempt in range(max_retries + 1):
        try:
            return fn(*args, **kwargs)
        except GithubException as exc:
            retryable = exc.status in (403, 429, 502, 503)
            if retryable and attempt < max_retries:
                retry_after = 2 ** attempt
                if exc.headers and "Retry-After" in exc.headers:
                    retry_after = int(exc.headers["Retry-After"])
                print(
                    f"  [retry] HTTP {exc.status}, sleeping {retry_after}s "
                    f"(attempt {attempt + 1}/{max_retries})",
                    flush=True,
                )
                time.sleep(retry_after)
            else:
                raise


# ---------- contributor discovery ----------


def discover_top_contributors(
    g: Github, org: str, repo_names: list[str], *, top: int = 10
) -> list[tuple[str, int]]:
    """Return the top contributors across the given repos, ranked by commits.

    Fetches the contributors endpoint for each repo in *repo_names* and
    aggregates per-user commit counts.
    """
    from collections import Counter

    print(
        f"Scanning {len(repo_names)} repo(s) in {org}: "
        f"{', '.join(repo_names)}",
        flush=True,
    )

    commit_counts: Counter[str] = Counter()

    for i, name in enumerate(repo_names, 1):
        print(f"  [{i}/{len(repo_names)}] {name}", flush=True)
        try:
            _core_limiter.acquire()
            repo = _with_retry(g.get_repo, f"{org}/{name}")
            _core_limiter.acquire()
            contributors = _with_retry(repo.get_contributors)
            for c in contributors:
                commit_counts[c.login] += c.contributions
        except GithubException as exc:
            if exc.status in (403, 404):
                print(f"         (skipped: HTTP {exc.status})", flush=True)
                continue
            raise

    ranked = commit_counts.most_common(top)
    print(f"\nScanned {len(repo_names)} repositories.", flush=True)
    return ranked


# ---------- selection helpers ----------


def parse_selection(raw: str, max_index: int) -> list[int]:
    """Parse a user selection string into 0-based indices.

    Accepts "all" or comma-separated 1-based numbers like "1,3,5".
    Raises ValueError on invalid input.
    """
    raw = raw.strip().lower()
    if raw == "all":
        return list(range(max_index))

    indices = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        num = int(part)
        if num < 1 or num > max_index:
            raise ValueError(
                f"Number {num} out of range (1-{max_index})"
            )
        indices.append(num - 1)

    if not indices:
        raise ValueError("No contributors selected")
    return sorted(set(indices))


def prompt_user_selection(
    contributors: list[tuple[str, int]],
) -> list[tuple[str, int]]:
    """Display contributors and interactively prompt for selection."""
    max_login_len = max(len(login) for login, _ in contributors)
    print(f"\nTop {len(contributors)} contributors (by commit count):\n")
    for i, (login, count) in enumerate(contributors, 1):
        print(f"  {i:>3}. {login:<{max_login_len}}  ({count:,} commits)")
    print()

    while True:
        try:
            raw = input('Select contributors (comma-separated numbers, or "all"): ')
            indices = parse_selection(raw, len(contributors))
            break
        except (ValueError, EOFError) as exc:
            print(f"  Invalid selection: {exc}. Try again.", flush=True)

    selected = [contributors[i] for i in indices]
    logins = ", ".join(login for login, _ in selected)
    print(f"\nSelected: {logins}\n", flush=True)
    return selected


# ---------- interactive prompts ----------


def prompt_with_default(prompt: str, default, cast=str):
    """Prompt for input, returning *default* (cast to *cast*) on empty input."""
    raw = input(f"{prompt} [{default}]: ").strip()
    if not raw:
        return cast(default)
    return cast(raw)


def prompt_token() -> str:
    """Return a GitHub token from the environment or interactive prompt."""
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        print("Using GitHub token from $GITHUB_TOKEN.", flush=True)
        return token
    token = getpass.getpass("GitHub personal access token: ").strip()
    if not token:
        print("Error: a GitHub token is required.", file=sys.stderr)
        sys.exit(1)
    return token


def infer_remote_info() -> tuple[str | None, str | None]:
    """Try to extract the GitHub org and repo name from the origin remote.

    Returns (org, repo) or (None, None) on failure.
    """
    try:
        url = subprocess.check_output(
            ["git", "remote", "get-url", "origin"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None, None

    # SSH:   git@github.com:ORG/repo.git
    m = re.match(r"git@github\.com:([^/]+)/([^/]+?)(?:\.git)?$", url)
    if m:
        return m.group(1), m.group(2)

    # HTTPS: https://github.com/ORG/repo.git
    m = re.match(r"https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?$", url)
    if m:
        return m.group(1), m.group(2)

    return None, None


def write_config(path: Path, config: dict) -> Path:
    """Write *config* as pretty-printed JSON and return the path."""
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return path


def run_wizard() -> dict:
    """Run the interactive setup wizard and return the config dict."""
    print("=" * 60)
    print("  GitHub Persona Builder - Setup")
    print("=" * 60)
    print()

    token = prompt_token()
    print()

    default_org, default_repo = infer_remote_info()

    if default_org:
        org = prompt_with_default("GitHub organization", default_org)
    else:
        org = input("GitHub organization: ").strip()
    if not org:
        print("Error: organization is required.", file=sys.stderr)
        sys.exit(1)
    print()

    repo_names: list[str] = []
    if default_repo:
        print(f"Current repository: {default_repo}")
        repo_names.append(default_repo)
    extra = input(
        "Additional repositories (comma-separated, or empty to skip): "
    ).strip()
    if extra:
        for name in extra.split(","):
            name = name.strip()
            if name and name not in repo_names:
                repo_names.append(name)
    if not repo_names:
        print("Error: at least one repository is required.", file=sys.stderr)
        sys.exit(1)
    print()

    g = Github(auth=Auth.Token(token), per_page=100)
    contributors = discover_top_contributors(g, org, repo_names, top=10)

    if not contributors:
        print("No contributors found.", file=sys.stderr)
        sys.exit(1)

    selected = prompt_user_selection(contributors)
    users = [login for login, _ in selected]

    print("-- Collection parameters (0 = all) --\n")
    max_reviews = prompt_with_default("Max PR reviews per user", 0, int)
    max_issues = prompt_with_default("Max authored issues per user", 0, int)
    max_authored_prs = prompt_with_default("Max authored PRs per user", 0, int)
    concurrency = prompt_with_default("Parallel workers", 4, int)
    output_dir = prompt_with_default("Output directory", f"{org}-contributions")
    print()

    return {
        "org": org,
        "users": users,
        "output_dir": output_dir,
        "max_reviews": max_reviews,
        "max_issues": max_issues,
        "max_authored_prs": max_authored_prs,
        "concurrency": concurrency,
    }


def main():
    config = run_wizard()

    config_path = Path("persona-config.json")
    write_config(config_path, config)

    print(f"Config written to {config_path}")
    print(
        f"\nTo collect contributions, run:\n"
        f"  python collect_contributions.py --config {config_path}\n"
    )


if __name__ == "__main__":
    main()
