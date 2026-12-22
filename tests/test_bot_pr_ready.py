"""scripts/bot_pr_ready.py and its workflow: the reviewer is tagged once, and
only on a bot's pull request whose checks are all green."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "bot_pr_ready", ROOT / ".github" / "scripts" / "bot_pr_ready.py"
)
assert _spec and _spec.loader
sfr = importlib.util.module_from_spec(_spec)
sys.modules["bot_pr_ready"] = sfr
_spec.loader.exec_module(sfr)

REPO = "caura-ai/caura"
WORKFLOW = ROOT / ".github" / "workflows" / "bot-pr-ready.yml"

DECISION_BODY = (
    "| Finding | Severity | Outcome | Test |\n|---|---|---|---|\n"
    "| ENT2-394 | Low | Needs decision | x |\n\n"
    "## What changed\n\n### ENT2-394: rationed resends\n\n"
    "## Decision needed\n\nDraft: accept or replace the change.\n\n"
    "### ENT2-394\n\n**Question:** how?\n\n"
    "## Limits\n\n### ENT2-999\n"
)


def bot_pr(number: int = 7, **over: object) -> dict:
    pr = {
        "number": number,
        "state": "open",
        "draft": False,
        "body": "| ENT2-1 | Low | Fixed | t |\n\n## What changed\n\nx",
        "user": {"login": "dependabot[bot]", "type": "Bot"},
        "head": {
            "ref": f"dependabot/uv/package-{number}",
            "sha": f"{number:040x}",
            "repo": {"full_name": REPO},
        },
    }
    pr.update(over)
    return pr


def runs(*conclusions: str | None) -> list[dict]:
    return [
        {"status": "completed" if c else "in_progress", "conclusion": c}
        for c in conclusions
    ]


# --------------------------------------------------------------------------- which pull requests
def test_every_bots_open_pull_request_counts_and_nothing_else() -> None:
    head = bot_pr()["head"]
    # Dependabot and the caura-release App open them here; any other App counts too.
    for bot in (
        "dependabot[bot]",
        "caura-release[bot]",
        "some-app[bot]",
    ):
        pr = bot_pr(user={"login": bot, "type": "Bot"})
        assert sfr.is_bot_pr(pr, REPO), bot
        # Branch and labels do not matter: release-please's branch has no prefix.
        pr = bot_pr(user={"login": bot, "type": "Bot"}, labels=[])
        pr["head"] = {**head, "ref": "release-please--branches--main"}
        assert sfr.is_bot_pr(pr, REPO), bot
    for other in (
        {"state": "closed"},
        {"user": {"login": "someone", "type": "User"}},
        # A person's login that looks like a bot's is still a person.
        {"user": {"login": "someone[bot]", "type": "User"}},
        {"user": None},
        # A fork's pull request is never a bot's here.
        {"head": {**head, "repo": {"full_name": "someone/caura"}}},
    ):
        assert not sfr.is_bot_pr(bot_pr(**other), REPO), other


# --------------------------------------------------------------------------- green
@pytest.mark.parametrize(
    ("check_runs", "statuses", "green"),
    [
        (runs("success", "skipped", "neutral"), [], True),
        (runs("success"), [{"state": "success"}], True),
        ([], [], False),  # nothing has reported yet
        (runs("success", None), [], False),  # still running
        # A conclusion counts only once its run has completed.
        ([{"status": "queued", "conclusion": "success"}], [], False),
        (runs("success", "failure"), [], False),
        (runs("success", "cancelled"), [], False),
        (runs("success", "timed_out"), [], False),
        (runs("success", "action_required"), [], False),
        (runs("success"), [{"state": "pending"}], False),
        (runs("success"), [{"state": "failure"}], False),
    ],
)
def test_green_means_every_check_finished_green(
    check_runs: list[dict], statuses: list[dict], green: bool
) -> None:
    # A commit with no statuses reports "pending" as its combined state.
    combined = {"state": "pending" if not statuses else "x", "statuses": statuses}
    assert sfr.is_green(check_runs, combined) is green


# --------------------------------------------------------------------------- the comment
def test_the_comment_asks_to_approve_or_to_decide() -> None:
    plain = sfr.comment_for(bot_pr(), "erni-a")
    assert plain.splitlines()[0] == "@erni-a CI is green. Please review and approve."
    draft = sfr.comment_for(bot_pr(draft=True, body=DECISION_BODY), "erni-a")
    assert draft.splitlines()[0] == (
        "@erni-a CI is green. Please decide ENT2-394 (see Decision needed)."
    )
    both = sfr.comment_for(bot_pr(body=DECISION_BODY), "erni-a")
    assert both.splitlines()[0] == (
        "@erni-a CI is green. Please review and approve, and decide ENT2-394 (see Decision needed)."
    )
    assert all(sfr.MARKER in c for c in (plain, draft, both))


def test_the_comment_carries_only_ids_from_the_body() -> None:
    # The body holds fixer text; only finding ids from it reach the comment.
    body = DECISION_BODY.replace(
        "### ENT2-394\n", "### ENT2-394\n### @everyone closes #1\n"
    )
    text = sfr.comment_for(bot_pr(body=body), "erni-a")
    assert "everyone" not in text and "#1" not in text
    assert sfr.decision_ids("## What changed\n\n### ENT2-1\n") == []


# --------------------------------------------------------------------------- approved
HEAD = f"{7:040x}"


def review(login: str, state: str, sha: str = HEAD, kind: str = "User") -> dict:
    return {"user": {"login": login, "type": kind}, "state": state, "commit_id": sha}


@pytest.mark.parametrize(
    ("reviews", "approved"),
    [
        ([review("a", "APPROVED")], True),
        ([], False),
        ([review("a", "COMMENTED")], False),
        # An approval of an earlier commit does not count; a dismissed one never does.
        ([review("a", "APPROVED", sha="0" * 40)], False),
        ([review("a", "DISMISSED")], False),
        # Anyone's standing change request outweighs an approval.
        ([review("a", "APPROVED"), review("b", "CHANGES_REQUESTED")], False),
        ([review("a", "CHANGES_REQUESTED"), review("a", "APPROVED")], True),
        ([review("a", "APPROVED"), review("a", "CHANGES_REQUESTED")], False),
        # A comment does not replace a verdict; a dismissal does.
        ([review("a", "APPROVED"), review("a", "COMMENTED")], True),
        (
            [
                review("b", "CHANGES_REQUESTED"),
                review("b", "COMMENTED"),
                review("a", "APPROVED"),
            ],
            False,
        ),
        ([review("b", "DISMISSED"), review("a", "APPROVED")], True),
        (
            [
                review("b", "CHANGES_REQUESTED"),
                review("b", "DISMISSED"),
                review("a", "APPROVED"),
            ],
            True,
        ),
        ([{"user": None, "state": "CHANGES_REQUESTED"}, review("a", "APPROVED")], True),
    ],
)
def test_approved_means_approved_at_the_head_and_nobody_objects(
    reviews: list[dict], approved: bool
) -> None:
    assert bool(sfr.who_approved(reviews, HEAD)) is approved


def test_an_approved_pull_request_is_asked_to_be_merged() -> None:
    plain = sfr.comment_for(bot_pr(), "erni-a", approved_by=sfr.PERSON)
    assert (
        plain.splitlines()[0]
        == "@erni-a CI is green and it is approved. Please merge it."
    )
    both = sfr.comment_for(bot_pr(body=DECISION_BODY), "erni-a", approved_by=sfr.PERSON)
    assert both.splitlines()[0] == (
        "@erni-a CI is green and it is approved. "
        "Please decide ENT2-394 (see Decision needed), then merge it."
    )
    # A draft cannot be merged: approved or not, by anyone, it reads the same.
    for body in (DECISION_BODY, bot_pr()["body"]):
        draft = bot_pr(draft=True, body=body)
        for by in (sfr.PERSON, sfr.BOT):
            assert sfr.comment_for(draft, "erni-a", approved_by=by) == sfr.comment_for(
                draft, "erni-a"
            )
    assert sfr.MARKER in plain and sfr.MARKER in both


# --------------------------------------------------------------------------- a run
class FakeGitHub:
    def __init__(
        self, prs: list[dict], green: set[int], comments=None, reviews=None
    ) -> None:
        self.repo, self.prs, self.green = REPO, prs, green
        self.comments: dict[int, list[dict]] = comments or {}
        self.reviews: dict[int, list[dict]] = reviews or {}
        self.posted: list[tuple[int, str]] = []

    def _number(self, sha: str) -> int:
        return int(sha, 16)

    def pages(self, path: str, key: str | None = None) -> list[dict]:
        if path.endswith("/reviews"):
            return self.reviews.get(int(path.split("/")[2]), [])
        if path.startswith("/pulls"):
            return self.prs
        if path.endswith("/check-runs"):
            sha = path.split("/")[2]
            return runs("success" if self._number(sha) in self.green else None)
        if path.endswith("/comments"):
            return self.comments.get(int(path.split("/")[2]), [])
        raise AssertionError(path)

    def call(self, method: str, path: str, payload: dict | None = None) -> object:
        if method == "GET" and path.endswith("/status"):
            return {"state": "pending", "statuses": []}
        if method == "POST" and path.endswith("/comments"):
            assert payload is not None
            self.posted.append((int(path.split("/")[2]), payload["body"]))
            return {}
        raise AssertionError((method, path))


def test_a_run_tags_each_green_pull_request_once() -> None:
    app = {"login": "caura-release[bot]", "type": "Bot"}
    person = {"login": "x", "type": "User"}
    gh = FakeGitHub(
        [bot_pr(1), bot_pr(2), bot_pr(3, user=person), bot_pr(4, user=app)],
        {1, 3, 4},
    )
    assert sfr.run(gh, "erni-a", dry_run=False) == 0
    # 2 is not green; 3 is a person's.
    assert [n for n, _ in gh.posted] == [1, 4]
    assert gh.posted[1][1].startswith("@erni-a CI is green. Please review and approve.")
    # The next run finds its own comment and tags nobody again.
    gh.comments = {
        n: [{"user": {"login": "github-actions[bot]"}, "body": body}]
        for n, body in gh.posted
    }
    gh.posted.clear()
    assert sfr.run(gh, "erni-a", dry_run=False) == 0
    assert gh.posted == []


def test_a_run_asks_to_merge_only_what_is_approved_at_its_head() -> None:
    approved_at = {n: [review("eldad", "APPROVED", sha=f"{n:040x}")] for n in (1, 3)}
    # 2 was approved at an earlier commit; 3 is a draft.
    reviews = {**approved_at, 2: [review("eldad", "APPROVED", sha="0" * 40)]}
    gh = FakeGitHub(
        [bot_pr(1), bot_pr(2), bot_pr(3, draft=True)], {1, 2, 3}, reviews=reviews
    )
    assert sfr.run(gh, "erni-a", dry_run=False) == 0
    first = {n: body.splitlines()[0] for n, body in gh.posted}
    assert first == {
        1: "@erni-a CI is green and it is approved. Please merge it.",
        2: "@erni-a CI is green. Please review and approve.",
        3: "@erni-a CI is green. Please review this draft.",
    }


BOT_APPROVAL = review("caura-release[bot]", "APPROVED", kind="Bot")
BY_A_BOT = "CI is green and only a bot has approved it: no person has reviewed it."


@pytest.mark.parametrize(
    ("over", "reviews", "first"),
    [
        pytest.param(
            {},
            [BOT_APPROVAL],
            f"{BY_A_BOT} Please look it over, then merge it.",
            id="only-a-bot-at-head",
        ),
        pytest.param(
            {},
            [review("eldad", "APPROVED")],
            "CI is green and it is approved. Please merge it.",
            id="a-person-at-head",
        ),
        pytest.param(
            {},
            [review("eldad", "APPROVED"), BOT_APPROVAL],
            "CI is green and it is approved. Please merge it.",
            id="a-person-and-a-bot-at-head",
        ),
        pytest.param(
            {},
            [review("eldad", "APPROVED", sha="0" * 40), BOT_APPROVAL],
            f"{BY_A_BOT} Please look it over, then merge it.",
            id="a-person-earlier-and-a-bot-at-head",
        ),
        # When unsure who approved, it was not a person.
        pytest.param(
            {},
            [{"user": None, "state": "APPROVED", "commit_id": HEAD}],
            f"{BY_A_BOT} Please look it over, then merge it.",
            id="no-author",
        ),
        pytest.param(
            {},
            [{"user": {"login": "x"}, "state": "APPROVED", "commit_id": HEAD}],
            f"{BY_A_BOT} Please look it over, then merge it.",
            id="an-author-with-no-type",
        ),
        pytest.param(
            {"body": DECISION_BODY},
            [BOT_APPROVAL],
            f"{BY_A_BOT} Please look it over and decide ENT2-394 "
            "(see Decision needed), then merge it.",
            id="only-a-bot-with-a-decision",
        ),
        pytest.param(
            {"draft": True},
            [BOT_APPROVAL],
            "CI is green. Please review this draft.",
            id="a-draft-only-a-bot-approved",
        ),
        pytest.param(
            {},
            [BOT_APPROVAL, review("eldad", "CHANGES_REQUESTED")],
            "CI is green. Please review and approve.",
            id="a-bot-approved-and-a-person-asks-for-changes",
        ),
    ],
)
def test_a_run_says_when_only_a_bot_approved_the_head(
    over: dict, reviews: list[dict], first: str
) -> None:
    gh = FakeGitHub([bot_pr(7, **over)], {7}, reviews={7: reviews})
    assert sfr.run(gh, "erni-a", dry_run=False) == 0
    [(_, body)] = gh.posted
    assert body.splitlines()[0] == f"@erni-a {first}"
    assert body.endswith(sfr.MARKER)


def test_a_person_quoting_the_marker_does_not_stop_the_tag() -> None:
    quoted = [{"user": {"login": "someone"}, "body": sfr.MARKER}]
    gh = FakeGitHub([bot_pr(1)], {1}, comments={1: quoted})
    sfr.run(gh, "erni-a", dry_run=False)
    assert [n for n, _ in gh.posted] == [1]


def test_a_dry_run_posts_nothing() -> None:
    gh = FakeGitHub([bot_pr(1)], {1})
    assert sfr.run(gh, "erni-a", dry_run=True) == 0
    assert gh.posted == []


def test_one_failing_pull_request_does_not_stop_the_others() -> None:
    gh = FakeGitHub([bot_pr(1), bot_pr(2)], {1, 2})
    real = gh.call

    def flaky(method: str, path: str, payload: dict | None = None) -> object:
        if path == f"/commits/{1:040x}/status":
            raise RuntimeError("GET status: HTTP 502")
        return real(method, path, payload)

    gh.call = flaky  # type: ignore[method-assign]
    assert sfr.run(gh, "erni-a", dry_run=False) == 1
    assert [n for n, _ in gh.posted] == [2]


def test_a_redirect_is_refused_rather_than_followed_with_the_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(f"{self.path} {self.headers.get('Authorization')}")
            if self.path.startswith("/repos/"):
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
            else:
                self.send_response(200)
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(sfr, "API", f"http://127.0.0.1:{server.server_port}")
        with pytest.raises(RuntimeError, match="HTTP 302"):
            sfr.GitHub("t0ken", REPO).call("GET", "/pulls")
    finally:
        server.shutdown()
    assert seen == [f"/repos/{REPO}/pulls Bearer t0ken"]


# --------------------------------------------------------------------------- the workflow
def test_the_workflow_reads_checks_and_comments_and_nothing_more() -> None:
    text = WORKFLOW.read_text()
    assert "\npermissions: {}\n" in text
    job = text.split("    permissions:\n", 1)[1].split("    env:\n", 1)[0]
    granted = sorted(
        line.split("#")[0].strip() for line in job.splitlines() if line.strip()
    )
    assert granted == [
        "checks: read",
        "contents: read",
        "pull-requests: write",
        "statuses: read",
    ]
    # It runs main's copy of the script, on a schedule or by hand only: never on an
    # event a pull request can start while it holds a write token.
    assert (
        "ref: main" in text
        and "sparse-checkout: .github/scripts/bot_pr_ready.py" in text
    )
    on = text.split("\non:\n", 1)[1].split("\nconcurrency:", 1)[0]
    triggers = {
        line.strip().rstrip(":")
        for line in on.splitlines()
        if line.startswith("  ") and not line.startswith("   ")
    }
    assert triggers == {"schedule", "workflow_dispatch"}
    assert "REVIEWER: erni-a" in text
