#!/usr/bin/env python3
"""Mirror all repositories of GitHub owners (git, wiki, issues, comments) into MIRROR_DIR.

Only reads GitHub. Nothing is deleted locally: a repository removed upstream stays.
Exit 1 if anything failed; MIRROR_DIR/.last-success is touched only after a complete run.
Env: OWNERS (space separated), TOKEN_<OWNER> (upper case, "-" as "_"), MIRROR_DIR.
"""

import base64
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

API = os.environ.get("GITHUB_API", "https://api.github.com")
WEB = os.environ.get("GITHUB_WEB", "https://github.com")
EXPORTS = {
    "issues": "issues?state=all&",
    "issue-comments": "issues/comments?",
    "review-comments": "pulls/comments?",
    "labels": "labels?",
    "milestones": "milestones?state=all&",
    "releases": "releases?",
}


def request(url, token):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "repo-mirror",
    }
    with urllib.request.urlopen(
        urllib.request.Request(url, headers=headers), timeout=60
    ) as response:
        return json.load(response), response.headers.get("Link") or ""


def pages(path, token):
    url = f"{API}/{path}per_page=100"
    items = []
    while url:
        page, link = request(url, token)
        items += page
        found = re.search(r'<([^>]+)>; rel="next"', link)
        url = found.group(1) if found else None
    return items


def git_env(token):
    """The token goes in through the environment: not into argv, not into the mirror's config."""
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return dict(
        os.environ,
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_COUNT="2",
        GIT_CONFIG_KEY_0=f"http.{WEB}/.extraHeader",
        GIT_CONFIG_VALUE_0=f"Authorization: Basic {basic}",
        # a detached gc would be killed when the oneshot unit ends
        GIT_CONFIG_KEY_1="gc.autoDetach",
        GIT_CONFIG_VALUE_1="false",
    )


def git(env, *args):
    done = subprocess.run(
        ["git", *args], env=env, capture_output=True, text=True, timeout=3600
    )
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[-300:])


def mirror(env, url, target):
    if (target / "HEAD").exists():
        # no --prune: a branch deleted upstream stays in the mirror
        git(env, "-C", str(target), "fetch", "--quiet", "--tags", "origin")
    else:
        partial = target.with_name(target.name + ".partial")
        shutil.rmtree(partial, ignore_errors=True)
        git(env, "clone", "--quiet", "--mirror", url, str(partial))
        partial.rename(target)
    if shutil.which("git-lfs"):
        git(env, "-C", str(target), "lfs", "fetch", "--all")


def export(owner, name, token, target, errors):
    target.mkdir(parents=True, exist_ok=True)
    for label, path in EXPORTS.items():
        try:
            items = pages(f"repos/{owner}/{name}/{path}", token)
        except urllib.error.HTTPError as err:
            if err.code not in (404, 410):  # issues or releases switched off
                errors.append(f"{owner}/{name} {label}: HTTP {err.code}")
            continue
        except Exception as err:
            errors.append(f"{owner}/{name} {label}: {type(err).__name__}")
            continue
        partial = target / f"{label}.json.partial"
        partial.write_text(json.dumps(items, indent=1), encoding="utf-8")
        partial.rename(target / f"{label}.json")


def owner_run(owner, token, root, errors):
    if request(f"{API}/users/{owner}", token)[0]["type"] == "Organization":
        repos = pages(f"orgs/{owner}/repos?type=all&", token)
    else:
        repos = pages("user/repos?affiliation=owner&", token)
    repos = [r for r in repos if r["owner"]["login"].lower() == owner.lower()]
    # a token that lost its access would otherwise look like a successful empty run
    if not any(r["private"] for r in repos):
        errors.append(f"{owner}: no private repository visible, check the token")
    env = git_env(token)
    base = root / owner
    base.mkdir(parents=True, exist_ok=True)
    (base / "repositories.json").write_text(
        json.dumps(repos, indent=1), encoding="utf-8"
    )
    for repo in repos:
        name = repo["name"]
        try:
            mirror(env, f"{WEB}/{owner}/{name}.git", base / f"{name}.git")
        except Exception as err:
            errors.append(f"{owner}/{name}: {err}")
        if repo.get("has_wiki"):
            try:
                mirror(env, f"{WEB}/{owner}/{name}.wiki.git", base / f"{name}.wiki.git")
            except Exception as err:
                if (
                    "not found" not in str(err).lower()
                ):  # wiki enabled but never written
                    errors.append(f"{owner}/{name} wiki: {err}")
        export(owner, name, token, base / f"{name}.meta", errors)
    print(f"{owner}: {len(repos)} repositories")


def main():
    root = pathlib.Path(os.environ["MIRROR_DIR"])
    owners = os.environ["OWNERS"].split()
    errors = []
    for owner in owners:
        token = os.environ.get("TOKEN_" + owner.upper().replace("-", "_"), "")
        try:
            if not token:
                raise RuntimeError("no token")
            owner_run(owner, token, root, errors)
        except Exception as err:
            errors.append(f"{owner}: {type(err).__name__}: {err}")
    for line in errors:
        print(f"FAILED {line}", file=sys.stderr)
    if errors or not owners:
        return 1
    (root / ".last-success").touch()
    return 0


if __name__ == "__main__":
    sys.exit(main())
