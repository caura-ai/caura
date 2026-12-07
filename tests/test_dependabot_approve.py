"""The Dependabot approval: what earns one, and what the workflow may touch.

``dependabot-approve.yml`` gives a Dependabot pull request the approving review
branch protection asks for, once it is green. That replaces a person's review,
so the rules in ``.github/scripts/dependabot_approve.py`` are the review: each
test here takes a pull request that would be approved and changes one fact.

The approval is posted with a token minted from the caura-release App, whose
key only main can read. The workflow's own token cannot approve here, and the
second half of this file keeps the workflow from growing a way around that.

What this file cannot see: branch protection's required checks, the
``release-please`` environment's branch rule, and the App's permissions. All
three are settings.
"""

from __future__ import annotations

import copy
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / ".github/scripts/dependabot_approve.py"
WORKFLOWS = REPO / ".github/workflows"
WORKFLOW = WORKFLOWS / "dependabot-approve.yml"

NAME = "caura-ai/caura"
HEAD = "a" * 40
REQUIRED = ["CI", "dco"]
BOT = {"login": "dependabot[bot]", "id": 49699333, "type": "Bot"}
PERSON = {"login": "someone", "id": 7, "type": "User"}


def _load_script() -> Any:
    spec = importlib.util.spec_from_file_location("dependabot_approve", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    # ``from __future__ import annotations`` leaves dataclass field types as
    # strings, which dataclasses resolves through sys.modules.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


approve = _load_script()


def _commit(sha: str = HEAD, **changes: Any) -> dict[str, Any]:
    commit = {
        "sha": sha,
        "author": dict(BOT),
        "committer": {"login": "web-flow", "id": 19864447},
        "commit": {"verification": {"verified": True, "reason": "valid"}},
    }
    commit.update(changes)
    return commit


def _run(name: str, conclusion: str | None = "success", status: str = "completed"):
    return {"name": name, "status": status, "conclusion": conclusion}


def _green() -> dict[str, Any]:
    """A pull request that earns an approval. Every test changes one thing."""
    return {
        "repo": NAME,
        "default_branch": "main",
        "pull": {
            "number": 7,
            "state": "open",
            "draft": False,
            "user": dict(BOT),
            "commits": 1,
            "labels": [{"name": "dependencies"}],
            "base": {"ref": "main", "repo": {"full_name": NAME}},
            "head": {
                "ref": "dependabot/pip/x-1.2.3",
                "sha": HEAD,
                "repo": {"full_name": NAME},
            },
        },
        "commits": [_commit()],
        "activity": [
            {
                "activity_type": "force_push",
                "actor": {"login": "dependabot[bot]"},
                "after": HEAD,
            }
        ],
        "behind_by": 0,
        "check_runs": [_run("CI"), _run("dco"), _run("Root tests")],
        "statuses": [],
        "reviews": [],
    }


def _decide(facts: dict[str, Any], required: list[str] | None = None) -> Any:
    return approve.decide(
        approve.Facts(**facts), REQUIRED if required is None else required
    )


def test_a_green_pull_request_dependabot_pushed_is_approved() -> None:
    decision = _decide(_green())
    assert decision.approve, decision.reason


def _spoofed_author(facts: dict[str, Any]) -> None:
    facts["commits"][0]["author"] = dict(PERSON)


def _same_login_other_account(facts: dict[str, Any]) -> None:
    facts["pull"]["user"] = {"login": "dependabot[bot]", "id": 1, "type": "Bot"}


def _second_commit_by_hand(facts: dict[str, Any]) -> None:
    # The commit claims Dependabot as its author. Only the push log and the
    # missing GitHub signature give it away.
    forged = _commit("b" * 40, committer=dict(PERSON))
    forged["commit"]["verification"] = {"verified": False, "reason": "unsigned"}
    facts["commits"] = [_commit("c" * 40), forged]
    facts["pull"]["commits"] = 2
    facts["pull"]["head"]["sha"] = "b" * 40
    facts["activity"][0] = {
        "activity_type": "push",
        "actor": {"login": "someone"},
        "after": "b" * 40,
    }


CHANGES = {
    "opened by a person": (
        lambda f: f["pull"].update(user=dict(PERSON)),
        "not opened by Dependabot",
    ),
    "a look-alike account": (_same_login_other_account, "not opened by Dependabot"),
    "a draft": (lambda f: f["pull"].update(draft=True), "draft"),
    "closed": (lambda f: f["pull"].update(state="closed"), "not open"),
    "another base branch": (
        lambda f: f["pull"]["base"].update(ref="release"),
        "base is not main",
    ),
    "a fork's head": (
        lambda f: f["pull"]["head"].update(repo={"full_name": "someone/caura"}),
        "fork",
    ),
    "a deleted head repository": (
        lambda f: f["pull"]["head"].update(repo=None),
        "fork",
    ),
    "the veto label": (
        lambda f: f["pull"]["labels"].append({"name": "status/blocked"}),
        "status/blocked",
    ),
    "rebased by hand": (
        lambda f: f["activity"][0].update(actor={"login": "someone"}),
        "not the last to push",
    ),
    "merged into by a person": (
        lambda f: f["activity"][0].update(activity_type="pr_merge"),
        "not the last to push",
    ),
    "the push is not the head": (
        lambda f: f["activity"][0].update(after="d" * 40),
        "not the last to push",
    ),
    "no push on record": (lambda f: f.update(activity=[]), "not the last to push"),
    "a commit added by hand": (_second_commit_by_hand, "not the last to push"),
    "an author that is not Dependabot": (_spoofed_author, "not authored by Dependabot"),
    "a committer that is not GitHub": (
        lambda f: f["commits"][0].update(committer=dict(PERSON)),
        "not committed by GitHub",
    ),
    "an unsigned commit": (
        lambda f: f["commits"][0]["commit"]["verification"].update(verified=False),
        "no valid signature",
    ),
    "commits that were not all read": (
        lambda f: f["pull"].update(commits=2),
        "every commit",
    ),
    "no commits": (lambda f: f.update(commits=[]), "every commit"),
    "no commits, and a count that agrees": (
        lambda f: (f.update(commits=[]), f["pull"].update(commits=0)),
        "every commit",
    ),
    "changes requested": (
        lambda f: f["reviews"].append(
            {
                "user": {"login": "erni-a"},
                "state": "CHANGES_REQUESTED",
                "commit_id": HEAD,
            }
        ),
        "changes requested by erni-a",
    ),
    "already approved at this commit": (
        lambda f: f["reviews"].append(
            {
                "user": {"login": "caura-release[bot]"},
                "state": "APPROVED",
                "commit_id": HEAD,
            }
        ),
        "already approved",
    ),
    "behind main": (lambda f: f.update(behind_by=3), "behind main by 3"),
    "a check still running": (
        lambda f: f["check_runs"].append(_run("Service tests", None, "in_progress")),
        "waiting for checks: Service tests",
    ),
    "a failed check that is not required": (
        lambda f: f["check_runs"].append(_run("Root tests", "failure")),
        "did not pass: Root tests",
    ),
    "a cancelled check": (
        lambda f: f["check_runs"].append(_run("Secret scan", "cancelled")),
        "did not pass: Secret scan",
    ),
    "a pending status": (
        lambda f: f["statuses"].append(
            {"context": "codecov/patch", "state": "pending"}
        ),
        "waiting for checks: codecov/patch",
    ),
    "a failed status": (
        lambda f: f["statuses"].append(
            {"context": "codecov/patch", "state": "failure"}
        ),
        "did not pass: codecov/patch",
    ),
    "a required check that has not reported": (
        lambda f: f.update(check_runs=[_run("CI"), _run("Root tests")]),
        "have not succeeded: dco",
    ),
    "a required check that was skipped": (
        lambda f: f.update(check_runs=[_run("CI", "skipped"), _run("dco")]),
        "have not succeeded: CI",
    ),
}


@pytest.mark.parametrize("name", sorted(CHANGES))
def test_one_changed_fact_withholds_the_approval(name: str) -> None:
    change, reason = CHANGES[name]
    facts = _green()
    change(facts)
    decision = _decide(facts)
    assert not decision.approve
    assert reason in decision.reason


def test_nothing_is_approved_when_no_check_is_required() -> None:
    decision = _decide(_green(), required=[])
    assert not decision.approve
    assert "no required checks" in decision.reason


@pytest.mark.parametrize(
    "reviews",
    [
        # An approval of an older commit is stale, so this head still needs one.
        [{"user": {"login": "erni-a"}, "state": "APPROVED", "commit_id": "e" * 40}],
        # The same reviewer came back and approved an earlier push.
        [
            {
                "user": {"login": "erni-a"},
                "state": "CHANGES_REQUESTED",
                "commit_id": "e" * 40,
            },
            {"user": {"login": "erni-a"}, "state": "APPROVED", "commit_id": "e" * 40},
        ],
        # A dismissed request no longer stands, and a comment changes nothing.
        [
            {"user": {"login": "erni-a"}, "state": "DISMISSED", "commit_id": "e" * 40},
            {"user": {"login": "erni-a"}, "state": "COMMENTED", "commit_id": HEAD},
        ],
    ],
)
def test_reviews_that_do_not_stand_in_the_way(reviews: list[dict[str, Any]]) -> None:
    facts = _green()
    facts["reviews"] = reviews
    assert _decide(facts).approve


def test_a_comment_does_not_withdraw_a_request_for_changes() -> None:
    facts = _green()
    facts["reviews"] = [
        {"user": {"login": "erni-a"}, "state": "CHANGES_REQUESTED", "commit_id": HEAD},
        {"user": {"login": "erni-a"}, "state": "COMMENTED", "commit_id": HEAD},
    ]
    assert not _decide(facts).approve


def test_checks_that_were_skipped_or_neutral_do_not_block() -> None:
    facts = _green()
    facts["check_runs"] += [_run("clients", "skipped"), _run("CodeQL", "neutral")]
    facts["statuses"] = [{"context": "codecov/patch", "state": "success"}]
    assert _decide(facts).approve


class FakeGitHub:
    """Serves one repository's pull requests from memory and records writes."""

    def __init__(
        self, pulls: dict[int, dict[str, Any]], others: list[dict] | None = None
    ):
        self.pulls = pulls
        self.others = others or []
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.reads: list[str] = []
        self.broken: set[int] = set()
        self.moves_before_approval: set[int] = set()

    def get(self, path: str, **params: Any) -> Any:
        self.reads.append(path)
        if path == "":
            return {"default_branch": "main"}
        if path == "/activity":
            number = next(
                n
                for n, f in self.pulls.items()
                if params["ref"] == "refs/heads/" + f["pull"]["head"]["ref"]
            )
            return self.pulls[number]["activity"]
        if path.startswith("/compare/"):
            sha = path.rsplit("...", 1)[1]
            return {"behind_by": self._by_sha(sha)["behind_by"]}
        if path.endswith("/status"):
            return {"statuses": self._by_sha(path.split("/")[2])["statuses"]}
        number = int(path.split("/")[2])
        if number in self.broken:
            raise RuntimeError(f"GET {path}: HTTP 502")
        pull = copy.deepcopy(self.pulls[number]["pull"])
        gathered = self.reads.count(path) > 1
        if gathered and number in self.moves_before_approval:
            pull["head"]["sha"] = "f" * 40
        return pull

    def pages(self, path: str, key: str | None = None, **params: Any) -> list[Any]:
        self.reads.append(path)
        if path == "/pulls":
            assert params == {"state": "open", "base": "main"}
            return [f["pull"] for f in self.pulls.values()] + self.others
        if path.endswith("/check-runs"):
            assert key == "check_runs"
            return self._by_sha(path.split("/")[2])["check_runs"]
        number = int(path.split("/")[2])
        return self.pulls[number][path.rsplit("/", 1)[1]]

    def post(self, path: str, body: dict[str, Any]) -> Any:
        self.posts.append((path, body))
        return {}

    def _by_sha(self, sha: str) -> dict[str, Any]:
        return next(f for f in self.pulls.values() if f["pull"]["head"]["sha"] == sha)


def _two_pulls() -> dict[int, dict[str, Any]]:
    green, red = _green(), _green()
    red["pull"]["number"] = 8
    red["pull"]["head"] = {
        "ref": "dependabot/npm/y-2",
        "sha": "9" * 40,
        "repo": {"full_name": NAME},
    }
    red["commits"] = [_commit("9" * 40)]
    red["activity"][0]["after"] = "9" * 40
    red["check_runs"] = [_run("CI", "failure"), _run("dco")]
    return {7: green, 8: red}


def test_a_dry_run_reports_and_writes_nothing() -> None:
    reader = FakeGitHub(_two_pulls())
    lines, ok = approve.run(reader, None, NAME, REQUIRED)
    assert ok
    assert lines == [
        f"#7 would approve at {HEAD[:8]} (dry run)",
        "#8 left alone: checks did not pass: CI",
    ]
    assert reader.posts == []


def test_switched_on_it_posts_one_approval_pinned_to_the_head() -> None:
    reader, approver = FakeGitHub(_two_pulls()), FakeGitHub({})
    lines, ok = approve.run(reader, approver, NAME, REQUIRED)
    assert ok
    assert lines[0] == f"#7 approved at {HEAD[:8]}"
    # The reading token writes nothing, and the only write there is at all is
    # one approving review of the commit that was checked.
    assert reader.posts == []
    assert [path for path, _ in approver.posts] == ["/pulls/7/reviews"]
    body = approver.posts[0][1]
    assert body["event"] == "APPROVE"
    assert body["commit_id"] == HEAD
    # A review that mentions Dependabot could be read by it as a command.
    assert "@" not in body["body"]


def test_a_head_that_moved_after_the_checks_is_not_approved() -> None:
    reader, approver = FakeGitHub(_two_pulls()), FakeGitHub({})
    reader.moves_before_approval = {7}
    lines, ok = approve.run(reader, approver, NAME, REQUIRED)
    assert ok
    assert lines[0] == "#7 left alone: the head moved before the approval"
    assert approver.posts == []


def test_pull_requests_dependabot_did_not_open_are_not_even_read() -> None:
    other = {"number": 9, "user": dict(PERSON)}
    reader = FakeGitHub(_two_pulls(), others=[other])
    lines, _ = approve.run(reader, None, NAME, REQUIRED)
    assert not any(line.startswith("#9") for line in lines)
    assert not any(path.startswith("/pulls/9") for path in reader.reads)


def test_one_unreadable_pull_request_fails_the_run_without_stopping_it() -> None:
    reader, approver = FakeGitHub(_two_pulls()), FakeGitHub({})
    reader.broken = {8}
    lines, ok = approve.run(reader, approver, NAME, REQUIRED)
    assert not ok
    assert lines[0] == f"#7 approved at {HEAD[:8]}"
    assert lines[1].startswith("#8 ERROR")


@pytest.mark.parametrize(
    ("env", "said"),
    [
        ({}, "MODE must be"),
        ({"MODE": "true"}, "MODE must be"),
        ({"MODE": "on"}, "no APPROVE_TOKEN"),
    ],
)
def test_an_unclear_mode_approves_nothing_and_calls_nothing(
    env: dict[str, str], said: str, monkeypatch, capsys
) -> None:
    for name in ("MODE", "APPROVE_TOKEN", "GITHUB_TOKEN", "GITHUB_REPOSITORY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    def no_calls(*_: Any, **__: Any) -> None:
        raise AssertionError("the API was called")

    monkeypatch.setattr(approve, "GitHub", no_calls)
    assert approve.main() == 2
    assert said in capsys.readouterr().out


def test_a_token_is_never_sent_over_plain_http() -> None:
    with pytest.raises(SystemExit):
        approve.GitHub("token", NAME, "http://api.github.com")


def test_the_script_knows_no_way_to_merge() -> None:
    text = SCRIPT.read_text()
    assert text.count(".post(") == 1
    for word in ("/merge", "auto_merge", "automerge", "enablePullRequestAutoMerge"):
        assert word not in text


# --- The workflow -----------------------------------------------------------


def _workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text())


def _triggers(document: dict[str, Any]) -> dict[str, Any]:
    # PyYAML reads the bare ``on:`` key as the boolean True (YAML 1.1).
    return document.get("on", document.get(True))


def _job_names(path: Path) -> set[str]:
    jobs = yaml.safe_load(path.read_text())["jobs"]
    return {job.get("name", key) for key, job in jobs.items()}


def _required_checks() -> list[str]:
    return _workflow()["env"]["REQUIRED_CHECKS"].split("\n")[:-1]


def test_it_runs_mains_copy_only_and_never_a_pull_requests() -> None:
    triggers = _triggers(_workflow())
    assert set(triggers) == {"workflow_run", "schedule", "workflow_dispatch"}
    assert triggers["workflow_run"]["types"] == ["completed"]
    assert triggers["workflow_run"]["branches"] == ["dependabot/**"]
    for job in _workflow()["jobs"].values():
        checkouts = [s for s in job["steps"] if "checkout@" in s.get("uses", "")]
        assert len(checkouts) == 1
        inputs = checkouts[0]["with"]
        assert "ref" not in inputs, "a checkout must take main, never the PR"
        assert "repository" not in inputs
        assert inputs["persist-credentials"] is False
        assert (
            job["steps"][-1]["run"] == "python3 .github/scripts/dependabot_approve.py"
        )


def test_every_required_check_is_a_job_of_a_workflow_that_wakes_this_one() -> None:
    required = _required_checks()
    assert required == [
        "CI",
        "dco",
        "Legacy-name ratchet",
        "Do-not-touch sentinel",
        "core-api image bakes a real version",
    ]
    watched = _triggers(_workflow())["workflow_run"]["workflows"]
    by_name = {
        yaml.safe_load(path.read_text())["name"]: path
        for path in sorted(WORKFLOWS.glob("*.yml"))
    }
    produced: set[str] = set()
    for name in watched:
        produced |= _job_names(by_name[name])
    assert set(required) <= produced
    # And no watched workflow is there for nothing.
    for name in watched:
        assert _job_names(by_name[name]) & set(required), name


def test_the_jobs_own_token_can_only_read() -> None:
    document = _workflow()
    assert document["permissions"] == {}
    assert set(document["jobs"]) == {"dry-run", "approve"}
    for job in document["jobs"].values():
        assert job["permissions"] == {
            "contents": "read",
            "pull-requests": "read",
            "checks": "read",
            "statuses": "read",
        }


def test_a_dry_run_holds_no_credential_that_can_approve() -> None:
    job = _workflow()["jobs"]["dry-run"]
    assert "environment" not in job
    assert "secrets." not in yaml.safe_dump(job)
    assert job["steps"][-1]["env"] == {
        "GITHUB_TOKEN": "${{ github.token }}",
        "MODE": "dry-run",
    }


def test_the_approval_token_is_minted_on_main_for_pull_requests_only() -> None:
    job = _workflow()["jobs"]["approve"]
    assert job["environment"] == "release-please"
    steps = job["steps"]
    assert steps[0]["name"] == "Require this repository's main branch"
    mint = steps[1]
    assert mint["id"] == "app-token"
    assert mint["with"] == {
        # The caura-release App's Client ID is public; only its key is secret.
        "client-id": "Iv23liJAMLLlQtdvIRd0",
        "private-key": "${{ secrets.RELEASE_APP_PRIVATE_KEY }}",
        "owner": "caura-ai",
        "repositories": "caura",
        # No contents permission: the token can review, not push or merge.
        "permission-pull-requests": "write",
    }
    assert steps[-1]["env"] == {
        "GITHUB_TOKEN": "${{ github.token }}",
        "APPROVE_TOKEN": "${{ steps.app-token.outputs.token }}",
        "MODE": "on",
    }
    # The key and the token it mints appear nowhere else in the job.
    text = yaml.safe_dump(job)
    assert text.count("secrets.") == 1
    assert text.count("steps.app-token.outputs.token") == 1


@pytest.mark.parametrize(
    ("override", "accepted"),
    [
        ({}, True),
        ({"GITHUB_EVENT_NAME": "schedule"}, True),
        ({"GITHUB_EVENT_NAME": "workflow_dispatch"}, True),
        ({"GITHUB_EVENT_NAME": "pull_request"}, False),
        ({"GITHUB_EVENT_NAME": "issue_comment"}, False),
        ({"GITHUB_REF": "refs/heads/dependabot/pip/x"}, False),
        ({"GITHUB_REF": "refs/tags/main"}, False),
        ({"GITHUB_REPOSITORY": "someone-else/caura"}, False),
        ({"REPOSITORY_ID": "1"}, False),
    ],
)
def test_the_source_guard_admits_only_this_repositorys_main(
    override: dict[str, str], accepted: bool
) -> None:
    guard = _workflow()["jobs"]["approve"]["steps"][0]
    env = {
        "PATH": os.environ["PATH"],
        "GITHUB_REPOSITORY": "caura-ai/caura",
        "REPOSITORY_ID": "1222639711",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_EVENT_NAME": "workflow_run",
    }
    env.update(override)
    assert guard["env"] == {"REPOSITORY_ID": "${{ github.repository_id }}"}
    result = subprocess.run(["bash", "-c", guard["run"]], env=env, check=False)
    assert (result.returncode == 0) is accepted


def test_only_the_variable_set_to_on_reaches_the_approving_job() -> None:
    jobs = _workflow()["jobs"]
    shared = (
        "github.repository == 'caura-ai/caura'",
        "(github.event_name != 'workflow_run' "
        "|| github.event.workflow_run.actor.login == 'dependabot[bot]')",
    )
    for job in jobs.values():
        for clause in shared:
            assert clause in job["if"]
    assert (
        "&& vars.DEPENDABOT_APPROVE_MODE == 'on' && !inputs.dry_run"
        in jobs["approve"]["if"]
    )
    assert (
        "&& vars.DEPENDABOT_APPROVE_MODE != 'off' "
        "&& (vars.DEPENDABOT_APPROVE_MODE != 'on' || inputs.dry_run)"
    ) in jobs["dry-run"]["if"]
    # A manual run is a dry run unless its box is unticked.
    dry_run = _triggers(_workflow())["workflow_dispatch"]["inputs"]["dry_run"]
    assert dry_run["type"] == "boolean"
    assert dry_run["default"] is True
