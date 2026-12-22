"""Approve a Dependabot pull request once it is green. It never merges.

Branch protection on main asks for one approving review. On a Dependabot pull
request that review was a person agreeing to a version bump the checks had
already tested. This script gives that approval, and a person still merges.

A pull request is approved only when all of this holds:

* Dependabot opened it, from a branch of this repository, against the default
  branch, and it is not a draft.
* Dependabot was the last to push the branch, and that push is the head. The
  repository's activity log says who moved a branch, and a commit cannot fake
  it. A rebase done by hand, or a commit added on top, fails here.
* Every commit is authored by Dependabot and signed by GitHub. The author
  alone proves nothing: anyone who can push can write that name on a commit.
* The branch is not behind the base. The next push dismisses an approval, so
  approving a branch that still needs a rebase is wasted.
* Every check and status on the head has finished and passed, and each
  required check is among them and succeeded.
* Nobody has asked for changes, and it does not carry the veto label.

Two tokens. The job's own token reads. The approval is posted with a token
minted from the caura-release App, because this repository does not let a
workflow's own token approve pull requests: with that setting on, anyone who
can push a branch could have a workflow approve their own pull request. The
App's key sits in an environment only main can use. Without that token this
script can only report (a dry run).

What it cannot do is bring a branch up to date. Dependabot takes
"@dependabot rebase" only from a person with push access. To a workflow's
token, and to any GitHub App, it answers "Sorry, only users with push access
can use that command" (dependabot/dependabot-core#9147). A pull request that
is behind is listed in the run summary and left for a person.

Standard library only: this runs before anything is installed.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

DEPENDABOT = "dependabot[bot]"
DEPENDABOT_ID = 49699333
GITHUB_SIGNER = "web-flow"
VETO_LABEL = "status/blocked"
PUSHES = {"branch_creation", "push", "force_push"}
PASSED = {"success", "neutral", "skipped"}
PAGE = 100
REVIEW_BODY = (
    "Approved by the Dependabot approval workflow: Dependabot pushed every "
    "commit here and all checks passed on {sha}. This is not a merge, and a "
    "new push dismisses it. Add the `" + VETO_LABEL + "` label to stop it "
    "approving this pull request again."
)


@dataclass(frozen=True)
class Facts:
    """Everything the decision reads, fetched before it is made."""

    repo: str
    default_branch: str
    pull: dict[str, Any]
    commits: list[dict[str, Any]]
    activity: list[dict[str, Any]]
    behind_by: int
    check_runs: list[dict[str, Any]]
    statuses: list[dict[str, Any]]
    reviews: list[dict[str, Any]]


@dataclass(frozen=True)
class Decision:
    approve: bool
    reason: str


def _skip(reason: str) -> Decision:
    return Decision(False, reason)


def _is_dependabot(user: dict[str, Any] | None) -> bool:
    return (
        bool(user)
        and user.get("login") == DEPENDABOT
        and user.get("id") == DEPENDABOT_ID
    )


def _foreign_commit(commit: dict[str, Any]) -> str | None:
    """Why this commit is not one GitHub signed for Dependabot, or None."""
    sha = str(commit.get("sha", "?"))[:8]
    if not _is_dependabot(commit.get("author")):
        return f"commit {sha} is not authored by Dependabot"
    if (commit.get("committer") or {}).get("login") != GITHUB_SIGNER:
        return f"commit {sha} was not committed by GitHub"
    verification = (commit.get("commit") or {}).get("verification") or {}
    if verification.get("verified") is not True:
        return f"commit {sha} has no valid signature"
    return None


def _latest_review_states(reviews: list[dict[str, Any]]) -> dict[str, str]:
    """Each reviewer's standing verdict. A comment does not replace one."""
    states: dict[str, str] = {}
    for review in reviews:
        login = (review.get("user") or {}).get("login")
        state = review.get("state")
        if login and state in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            states[login] = state
    return states


def _checks(facts: Facts, required: list[str]) -> Decision | None:
    """A reason to wait or refuse because of the checks, or None when green."""
    waiting = sorted(
        {run["name"] for run in facts.check_runs if run.get("status") != "completed"}
        | {s["context"] for s in facts.statuses if s.get("state") == "pending"}
    )
    if waiting:
        return _skip("waiting for checks: " + ", ".join(waiting))
    failed = sorted(
        {run["name"] for run in facts.check_runs if run.get("conclusion") not in PASSED}
        | {s["context"] for s in facts.statuses if s.get("state") != "success"}
    )
    if failed:
        return _skip("checks did not pass: " + ", ".join(failed))
    succeeded = {
        run["name"] for run in facts.check_runs if run.get("conclusion") == "success"
    } | {s["context"] for s in facts.statuses}
    missing = [name for name in required if name not in succeeded]
    if missing:
        return _skip("required checks have not succeeded: " + ", ".join(missing))
    return None


def decide(facts: Facts, required: list[str]) -> Decision:
    """Whether to approve this pull request, and the reason either way."""
    pull = facts.pull
    head = pull.get("head") or {}
    base = pull.get("base") or {}
    sha = head.get("sha")
    if not required:
        return _skip("no required checks are configured")
    if not _is_dependabot(pull.get("user")):
        return _skip("not opened by Dependabot")
    if pull.get("state") != "open" or pull.get("draft"):
        return _skip("not open, or a draft")
    if (base.get("repo") or {}).get("full_name") != facts.repo:
        return _skip("the base is another repository")
    if base.get("ref") != facts.default_branch:
        return _skip(f"the base is not {facts.default_branch}")
    if (head.get("repo") or {}).get("full_name") != facts.repo:
        return _skip("the head is a fork")
    labels = {label.get("name") for label in pull.get("labels") or []}
    if VETO_LABEL in labels:
        return _skip(f"labelled {VETO_LABEL}")

    last_push = facts.activity[0] if facts.activity else {}
    if (
        (last_push.get("actor") or {}).get("login") != DEPENDABOT
        or last_push.get("activity_type") not in PUSHES
        or last_push.get("after") != sha
    ):
        return _skip("Dependabot was not the last to push this branch")
    if not facts.commits or len(facts.commits) != pull.get("commits"):
        return _skip("could not read every commit")
    for commit in facts.commits:
        foreign = _foreign_commit(commit)
        if foreign:
            return _skip(foreign)
    if facts.commits[-1].get("sha") != sha:
        return _skip("the head moved while it was being read")

    states = _latest_review_states(facts.reviews)
    objectors = sorted(u for u, state in states.items() if state == "CHANGES_REQUESTED")
    if objectors:
        return _skip("changes requested by " + ", ".join(objectors))
    if any(
        review.get("state") == "APPROVED" and review.get("commit_id") == sha
        for review in facts.reviews
    ):
        return _skip("already approved at this commit")

    if facts.behind_by:
        return _skip(
            f"behind {facts.default_branch} by {facts.behind_by}: "
            "a person has to comment `@dependabot rebase`"
        )
    return _checks(facts, required) or Decision(True, "every check passed")


class GitHub:
    """The few REST calls this needs, for one repository."""

    def __init__(self, token: str, repo: str, api: str = "https://api.github.com"):
        if not api.startswith("https://"):
            raise SystemExit(f"refusing to send a token to {api}")
        self._token = token
        self._root = f"{api.rstrip('/')}/repos/{repo}"

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        request = urllib.request.Request(
            self._root + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self._token}",
                "User-Agent": "dependabot-approve",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:300]
            raise RuntimeError(
                f"{method} {path}: HTTP {error.code} {detail}"
            ) from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise RuntimeError(f"{method} {path}: {error}") from error

    def get(self, path: str, **params: Any) -> Any:
        query = urllib.parse.urlencode(params)
        return self._call("GET", path + (f"?{query}" if query else ""))

    def pages(self, path: str, key: str | None = None, **params: Any) -> list[Any]:
        items: list[Any] = []
        page = 1
        while True:
            batch = self.get(path, per_page=PAGE, page=page, **params)
            batch = batch[key] if key else batch
            items.extend(batch)
            if len(batch) < PAGE:
                return items
            page += 1

    def post(self, path: str, body: dict[str, Any]) -> Any:
        return self._call("POST", path, body)


def gather(github: GitHub, repo: str, default_branch: str, number: int) -> Facts:
    pull = github.get(f"/pulls/{number}")
    sha = pull["head"]["sha"]
    base = urllib.parse.quote(default_branch, safe="")
    compare = github.get(f"/compare/{base}...{sha}", per_page=1)
    return Facts(
        repo=repo,
        default_branch=default_branch,
        pull=pull,
        commits=github.pages(f"/pulls/{number}/commits"),
        activity=github.get(
            "/activity", ref=f"refs/heads/{pull['head']['ref']}", per_page=1
        ),
        behind_by=int(compare["behind_by"]),
        check_runs=github.pages(
            f"/commits/{sha}/check-runs", key="check_runs", filter="latest"
        ),
        statuses=github.get(f"/commits/{sha}/status", per_page=PAGE)["statuses"],
        reviews=github.pages(f"/pulls/{number}/reviews"),
    )


def approve(reader: GitHub, approver: GitHub, number: int, sha: str) -> bool:
    """Approve at exactly this commit. False if the head moved meanwhile."""
    if reader.get(f"/pulls/{number}")["head"]["sha"] != sha:
        return False
    approver.post(
        f"/pulls/{number}/reviews",
        {"commit_id": sha, "event": "APPROVE", "body": REVIEW_BODY.format(sha=sha[:8])},
    )
    return True


def run(
    reader: GitHub, approver: GitHub | None, repo: str, required: list[str]
) -> tuple[list[str], bool]:
    """One line per open Dependabot pull request, and whether all were read.

    With no approver this is a dry run: it reports and approves nothing.
    """
    default_branch = reader.get("")["default_branch"]
    pulls = reader.pages("/pulls", state="open", base=default_branch)
    lines: list[str] = []
    ok = True
    for listed in pulls:
        if not _is_dependabot(listed.get("user")):
            continue
        number = listed["number"]
        try:
            facts = gather(reader, repo, default_branch, number)
            decision = decide(facts, required)
            sha = facts.pull["head"]["sha"]
            if not decision.approve:
                outcome = f"left alone: {decision.reason}"
            elif approver is None:
                outcome = f"would approve at {sha[:8]} (dry run)"
            elif approve(reader, approver, number, sha):
                outcome = f"approved at {sha[:8]}"
            else:
                outcome = "left alone: the head moved before the approval"
        except (RuntimeError, KeyError, TypeError, ValueError) as error:
            ok = False
            outcome = f"ERROR: {error!r}"
        lines.append(f"#{number} {outcome}")
    return lines or ["no open Dependabot pull requests"], ok


def main() -> int:
    mode = os.environ.get("MODE", "")
    if mode not in {"on", "dry-run"}:
        print(f"MODE must be 'on' or 'dry-run', not {mode!r}: approving nothing")
        return 2
    approve_token = os.environ.get("APPROVE_TOKEN", "")
    if mode == "on" and not approve_token:
        print("MODE is 'on' but there is no APPROVE_TOKEN: approving nothing")
        return 2
    repo = os.environ["GITHUB_REPOSITORY"]
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    required = [
        line.strip()
        for line in os.environ.get("REQUIRED_CHECKS", "").splitlines()
        if line.strip()
    ]
    reader = GitHub(os.environ["GITHUB_TOKEN"], repo, api)
    approver = GitHub(approve_token, repo, api) if mode == "on" else None
    try:
        lines, ok = run(reader, approver, repo, required)
    except RuntimeError as error:
        lines, ok = [f"ERROR: {error}"], False
    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"### Dependabot approvals ({mode})\n\n")
            handle.writelines(f"- {line}\n" for line in lines)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
