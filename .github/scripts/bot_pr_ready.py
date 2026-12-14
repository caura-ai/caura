#!/usr/bin/env python3
"""Tag the reviewer on bots' pull requests once their checks are green.

Dependabot and the caura-release App (release-please's release pull requests)
open pull requests here and stop. CI runs after they have gone, and nothing
tells the reviewer when one has turned green, so the wait happens here:
bot-pr-ready.yml runs this with this repository's own token.

This is a copy of scripts/bot_pr_ready.py in caura-ai/caura-ops, which is a
copy of caura-enterprise's. Below this docstring every copy is the same:
change all of them or none. caura-ops's automations registry lists the copies.

A bot's pull request is one opened by a GitHub App (user type "Bot") from a
branch in this repository. Each open one whose head commit is green gets one
comment that mentions the reviewer: to approve it, or to decide the questions
under its "Decision needed" heading (the security fixers' pull requests carry
one). Green means at least one check run, every latest check run completed as
success, neutral or skipped, and no commit status other than success. If the
head commit is already approved and nobody's latest review asks for changes,
the comment asks to merge it instead. When none of the approvals at the head
commit is a person's (an author of type "User"), it says that only a bot has
approved it and no person has reviewed it, and asks to look it over before
merging. An account of type "User" that automation drives cannot be told
apart from a person, so its approval counts as a person's. The comment carries
a marker, so a pull request is tagged once; a later push does not tag again,
and an approval that comes after the tag does not change it.

It only reads and comments. It never approves, marks a draft ready or merges.

    .github/scripts/bot_pr_ready.py --repo caura-ai/caura --reviewer <login> [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
COMMENTER = "github-actions[bot]"
MARKER = "<!-- bot-pr-ready -->"
GREEN = frozenset({"success", "neutral", "skipped"})
VERDICTS = frozenset({"APPROVED", "CHANGES_REQUESTED", "DISMISSED"})
PERSON, BOT = "person", "bot"  # who approved the head commit
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
REPO = re.compile(r"caura-ai/[A-Za-z0-9._-]+")
FINDING = re.compile(r"(?m)^### ([A-Z0-9]+-[0-9]+)\s*$")
MAX_PAGES = 10


# --------------------------------------------------------------------------- rules
def is_bot_pr(pr: dict, repo: str) -> bool:
    """An open pull request a GitHub App opened, from a branch in this repository."""
    head = pr.get("head") or {}
    return (
        pr.get("state") == "open"
        and (pr.get("user") or {}).get("type") == "Bot"
        and (head.get("repo") or {}).get("full_name") == repo
    )


def is_green(check_runs: list[dict], status: dict) -> bool:
    """Every latest check run finished green and no commit status says otherwise.

    GitHub reports a commit with no statuses at all as "pending", so only the
    statuses themselves are judged, not the combined state.
    """
    if not check_runs:
        return False
    for run in check_runs:
        if run.get("status") != "completed" or run.get("conclusion") not in GREEN:
            return False
    return all(s.get("state") == "success" for s in status.get("statuses") or [])


def who_approved(reviews: list[dict], sha: str) -> str:
    """PERSON or BOT if approved at this head commit, "" if not approved.

    Approved means an approval at this head commit and nobody's standing verdict
    asking for changes. Each reviewer's latest approval, change request or
    dismissal is their verdict; a comment does not replace it. An approval of an
    earlier commit does not count. It is PERSON when an approval at the head
    commit has an author of type "User", and BOT when none has: an author of any
    other type ("Bot" for an App), or none at all, is not a person.
    """
    verdicts: dict[str, str] = {}
    for review in reviews:
        login, state = (review.get("user") or {}).get("login"), review.get("state")
        if login and state in VERDICTS:
            verdicts[login] = state
    if "CHANGES_REQUESTED" in verdicts.values():
        return ""
    authors = [
        (r.get("user") or {}).get("type")
        for r in reviews
        if r.get("state") == "APPROVED" and r.get("commit_id") == sha
    ]
    if "User" in authors:
        return PERSON
    return BOT if authors else ""


def decision_ids(body: str) -> list[str]:
    """The findings listed under the body's "Decision needed" heading."""
    _, found, rest = body.partition("\n## Decision needed")
    if not found:
        return []
    section = re.split(r"(?m)^## ", rest, maxsplit=1)[0]
    return list(dict.fromkeys(FINDING.findall(section)))


def already_tagged(comments: list[dict]) -> bool:
    return any(
        (c.get("user") or {}).get("login") == COMMENTER and MARKER in str(c.get("body"))
        for c in comments
    )


def comment_for(pr: dict, reviewer: str, *, approved_by: str = "") -> str:
    """The tag. Only ids and the reviewer's login: no text from the pull request.

    approved_by is who approved the head commit (see who_approved()). A draft
    cannot be merged, so its tag reads the same approved or not.
    """
    ids = decision_ids(str(pr.get("body") or ""))
    asks = ", ".join(ids)
    state = "CI is green."
    if ids and pr.get("draft"):
        ask = f"Please decide {asks} (see Decision needed)."
    elif pr.get("draft"):
        ask = "Please review this draft."
    elif approved_by == PERSON:
        state = "CI is green and it is approved."
        ask = "Please merge it."
        if ids:
            ask = f"Please decide {asks} (see Decision needed), then merge it."
    elif approved_by == BOT:
        state = "CI is green and only a bot has approved it: no person has reviewed it."
        decide = f" and decide {asks} (see Decision needed)" if ids else ""
        ask = f"Please look it over{decide}, then merge it."
    elif ids:
        ask = f"Please review and approve, and decide {asks} (see Decision needed)."
    else:
        ask = "Please review and approve."
    return f"@{reviewer} {state} {ask}\n\n{MARKER}"


# --------------------------------------------------------------------------- GitHub
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would resend the Authorization header to wherever a redirect points; a
    redirect is an error here instead."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


OPENER = urllib.request.build_opener(_NoRedirect)


class GitHub:
    def __init__(self, token: str, repo: str) -> None:
        self.token, self.repo = token, repo

    def call(self, method: str, path: str, payload: dict | None = None) -> object:
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            f"{API}/repos/{self.repo}{path}",
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                **({"Content-Type": "application/json"} if data else {}),
            },
        )
        try:
            with OPENER.open(req, timeout=30) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:200].decode("utf-8", "replace")
            raise RuntimeError(f"{method} {path}: HTTP {exc.code} {detail}") from None
        except OSError as exc:  # unreachable or timed out; never the request's headers
            raise RuntimeError(f"{method} {path}: {type(exc).__name__}") from None
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            raise RuntimeError(f"{method} {path}: the response is not JSON") from None

    def pages(self, path: str, key: str | None = None) -> list[dict]:
        out: list[dict] = []
        sep = "&" if "?" in path else "?"
        for page in range(1, MAX_PAGES + 1):
            res = self.call("GET", f"{path}{sep}per_page=100&page={page}")
            items = res.get(key, []) if key and isinstance(res, dict) else res
            if not isinstance(items, list):
                raise RuntimeError(f"GET {path}: not a list")
            out += items
            if len(items) < 100:
                return out
        raise RuntimeError(f"GET {path}: more than {MAX_PAGES} pages")


def run(gh: GitHub, reviewer: str, *, dry_run: bool) -> int:
    prs = [pr for pr in gh.pages("/pulls?state=open") if is_bot_pr(pr, gh.repo)]
    failed = 0
    for pr in prs:
        number, sha = pr["number"], pr["head"]["sha"]
        try:
            runs = gh.pages(f"/commits/{sha}/check-runs", key="check_runs")
            status = gh.call("GET", f"/commits/{sha}/status")
            if not is_green(runs, status if isinstance(status, dict) else {}):
                print(f"#{number}: not green yet")
                continue
            if already_tagged(gh.pages(f"/issues/{number}/comments")):
                print(f"#{number}: already tagged")
                continue
            by = who_approved(gh.pages(f"/pulls/{number}/reviews"), sha)
            body = comment_for(pr, reviewer, approved_by=by)
            if dry_run:
                print(f"#{number}: would comment: {body.splitlines()[0]}")
                continue
            gh.call("POST", f"/issues/{number}/comments", {"body": body})
            print(f"#{number}: tagged {reviewer}")
        except RuntimeError as exc:
            failed += 1
            print(f"#{number}: {exc}", file=sys.stderr)
    print(f"{len(prs)} open bot pull request(s), {failed} failed")
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--repo", required=True)
    ap.add_argument("--reviewer", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if not REPO.fullmatch(a.repo):
        raise SystemExit(f"{a.repo!r} is not a caura-ai repository")
    if not LOGIN.fullmatch(a.reviewer):
        raise SystemExit(f"{a.reviewer!r} is not a GitHub login")
    token = os.environ.get("GH_TOKEN", "")
    if not token:
        raise SystemExit("GH_TOKEN is not set")
    return run(GitHub(token, a.repo), a.reviewer, dry_run=a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
