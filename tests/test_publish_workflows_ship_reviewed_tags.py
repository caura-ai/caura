"""Every publish workflow ships only a tag that main already contains.

A tag can name any commit, and a release or a manual run can name any tag, so
"it was tagged" says nothing about whether the code was reviewed. These checks
pin the shape that ties a publish to review instead:

* a run starts only from a tag push, a published release, or a manual run that
  names an existing tag, and every checkout takes ``refs/tags/<tag>``, never a
  branch;
* the job that builds what is published first proves the tagged commit is on
  main (``git merge-base --is-ancestor``), before it builds anything;
* the job holding the publishing credential runs in a GitHub environment and
  runs no repository code beside it where it does not have to, and npm
  authenticates by trusted publishing (OIDC) instead of a stored token;
* images are pushed with a credential held in the ``ghcr`` and ``ghcr-release``
  environments, and no job asks for the run token's package scope, so the image
  packages need not give this repository's Actions a write role, which a
  workflow on any branch could otherwise use by requesting that scope;
* only a release event pushes from ``ghcr-release``, which has no reviewers; a
  manual run pushes from ``ghcr``, and no other job names ``ghcr-release``;
* an image's moving tags (``vX.Y``, ``vX``, ``latest``) move only for the
  newest stable release in their line, so approving or re-publishing an older
  release cannot move them back to it.

WHAT A WORKFLOW FILE CANNOT PROVE, so the green is not read as more than it is:
that each environment except ``ghcr-release`` carries required reviewers, that
each has a deployment rule (``ghcr-release``: ``backend-v*`` tags only), and
that only the release automation and admins may create release tags. Those
are repository settings, and a run started from a ref whose workflow file was
edited would not execute the checks pinned here; the environment's rules apply
regardless.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[1]
WORKFLOWS = REPO / ".github/workflows"
PUBLISH = sorted(WORKFLOWS.glob("publish-*.yml"))
NPM = [path for path in PUBLISH if path.name.startswith("publish-npm-")]
PYPI = [path for path in PUBLISH if path.name.startswith("publish-python-")]
ON_MAIN = "The tag must point at a commit on main"
GHCR_PUSH_TOKEN = "${{ secrets.GHCR_PUSH_TOKEN }}"
DOCKER = WORKFLOWS / "publish-docker.yml"
MOVING = "Find which moving tags this release may move"
# A release pushes from the unreviewed environment, a manual run from the
# reviewed one. The behaviour test below reads which is which from this text.
DOCKER_ENVIRONMENT = "${{ github.event_name == 'release' && 'ghcr-release' || 'ghcr' }}"

ENVIRONMENT = {
    "publish-docker.yml": DOCKER_ENVIRONMENT,
    "publish-python-collaboration-clients.yml": "pypi-collaboration",
    **{path.name: "npm" for path in NPM},
    **{
        path.name: "pypi"
        for path in PYPI
        if path.name != "publish-python-collaboration-clients.yml"
    },
}


def _ids(path: Path) -> str:
    return path.name


def _load(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text())


def _triggers(document: dict[str, Any]) -> dict[str, Any]:
    # PyYAML reads the bare ``on:`` key as the boolean True (YAML 1.1).
    return document.get("on", document.get(True))


def _is_checkout(step: dict[str, Any]) -> bool:
    return "actions/checkout@" in step.get("uses", "")


def _builds_the_release(job: dict[str, Any]) -> bool:
    """A job whose output is what gets published: an artifact or an image."""
    return any(
        "actions/upload-artifact@" in step.get("uses", "")
        or "docker/build-push-action@" in step.get("uses", "")
        for step in job.get("steps", [])
    )


def _permissions(document: dict[str, Any], job: dict[str, Any]) -> dict[str, str]:
    return job.get("permissions", document.get("permissions")) or {}


def _environment(job: dict[str, Any]) -> str | None:
    environment = job.get("environment")
    if isinstance(environment, dict):
        return environment.get("name")
    return environment


def _step(path: Path, name: str) -> dict[str, Any]:
    for job in _load(path)["jobs"].values():
        for step in job.get("steps", []):
            if step.get("name") == name:
                return step
    raise AssertionError(f"{path.name} has no {name!r} step")


def test_the_scan_finds_every_publish_workflow() -> None:
    """Guards every parametrized check below against passing over nothing."""
    assert {path.name for path in PUBLISH} == set(ENVIRONMENT)
    assert len(NPM) == 4
    assert len(PYPI) == 5


@pytest.mark.parametrize("path", PUBLISH, ids=_ids)
def test_a_publish_starts_only_from_a_tag_a_release_or_a_named_tag(
    path: Path,
) -> None:
    triggers = _triggers(_load(path))
    assert set(triggers) <= {"push", "release", "workflow_dispatch"}
    if "push" in triggers:
        assert set(triggers["push"]) == {"tags"}, "a branch push must not publish"
    if "release" in triggers:
        assert triggers["release"]["types"] == ["published"]
    inputs = (triggers.get("workflow_dispatch") or {}).get("inputs") or {}
    assert "tag" in inputs, "a manual run must name the existing tag it publishes"
    assert inputs["tag"]["required"] is True
    assert inputs["tag"]["type"] == "string"


@pytest.mark.parametrize("path", PUBLISH, ids=_ids)
def test_every_checkout_takes_the_tag_and_never_a_branch(path: Path) -> None:
    checkouts = [
        step
        for job in _load(path)["jobs"].values()
        for step in job.get("steps", [])
        if _is_checkout(step)
    ]
    assert checkouts
    for step in checkouts:
        assert str((step.get("with") or {}).get("ref", "")).startswith("refs/tags/")


@pytest.mark.parametrize("path", PUBLISH, ids=_ids)
def test_the_build_proves_its_tag_is_on_main_before_building(path: Path) -> None:
    jobs = [job for job in _load(path)["jobs"].values() if _builds_the_release(job)]
    assert jobs, f"{path.name}: no job builds what it publishes"
    for job in jobs:
        steps = job["steps"]
        checkout = next(i for i, step in enumerate(steps) if _is_checkout(step))
        # The whole history, so main is there to compare against.
        assert steps[checkout]["with"].get("fetch-depth") == 0
        assert steps[checkout + 1].get("name") == ON_MAIN


def test_every_publish_workflow_runs_the_same_ancestry_check() -> None:
    """One script, so the behaviour test below covers every copy of it."""
    scripts = {path.name: _step(path, ON_MAIN)["run"] for path in PUBLISH}
    assert len(set(scripts.values())) == 1, scripts


def _git(repo: Path, *args: str) -> str:
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(repo),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.mark.parametrize(
    ("head", "has_main", "accepted"),
    [
        ("main tip", True, True),
        ("older main commit", True, True),
        ("commit main never merged", True, False),
        ("main tip", False, False),
    ],
)
def test_the_ancestry_check_admits_only_commits_on_main(
    tmp_path: Path, head: str, has_main: bool, accepted: bool
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "first")
    older = _git(repo, "rev-parse", "HEAD")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "second")
    tip = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "unreviewed", older)
    _git(repo, "commit", "-q", "--allow-empty", "-m", "never merged")
    side = _git(repo, "rev-parse", "HEAD")
    # actions/checkout with fetch-depth 0 leaves main as a remote-tracking ref.
    if has_main:
        _git(repo, "update-ref", "refs/remotes/origin/main", tip)
    target = {"main tip": tip, "older main commit": older}.get(head, side)
    _git(repo, "checkout", "-q", "--detach", target)
    # A job's defaults may run it from a package directory, not the root.
    (repo / "clients").mkdir()

    result = _run(
        _step(PUBLISH[0], ON_MAIN)["run"],
        {"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1"},
        repo / "clients",
    )
    assert (result.returncode == 0) is accepted, result.stdout + result.stderr
    if not accepted:
        assert "::error::" in result.stdout


@pytest.mark.parametrize("path", PUBLISH, ids=_ids)
def test_the_publishing_credential_is_held_only_in_an_environment(
    path: Path,
) -> None:
    document = _load(path)
    holders = [
        job
        for job in document["jobs"].values()
        if {"id-token", "packages"}
        & {
            scope
            for scope, level in _permissions(document, job).items()
            if level == "write"
        }
        or GHCR_PUSH_TOKEN in json.dumps(job)
    ]
    assert holders, f"{path.name}: no job holds a publishing credential"
    for job in holders:
        assert _environment(job) == ENVIRONMENT[path.name]


def test_no_job_asks_for_the_run_tokens_package_write() -> None:
    """Images are pushed with a credential the ``ghcr`` environment holds, so
    no workflow here needs the run token's package scope, and the packages can
    deny this repository's Actions write access without breaking a release."""
    found = [
        f"{path.name}:{name}"
        for path in sorted(WORKFLOWS.glob("*.yml"))
        for name, job in _load(path)["jobs"].items()
        if _permissions(_load(path), job).get("packages") == "write"
    ]
    assert found == []


def test_every_registry_login_uses_the_ghcr_environment_credential() -> None:
    logins = [
        (path.name, name, job, step.get("with", {}))
        for path in sorted(WORKFLOWS.glob("*.yml"))
        for name, job in _load(path)["jobs"].items()
        for step in job.get("steps", [])
        if "docker/login-action@" in step.get("uses", "")
    ]
    assert logins, "no workflow logs in to a registry; the scan has gone blind"
    for workflow, name, job, inputs in logins:
        assert inputs == {
            "registry": "ghcr.io",
            "username": "${{ secrets.GHCR_PUSH_USERNAME }}",
            "password": GHCR_PUSH_TOKEN,
        }, f"{workflow}:{name}"
        assert _environment(job) == DOCKER_ENVIRONMENT, f"{workflow}:{name}"


def _environment_on(expression: str, event: str) -> str:
    """What GitHub resolves ``<event test> && 'a' || 'b'`` to for ``event``.

    Only this one shape is read; anything else fails, so a rewrite of the
    expression has to come back here rather than slip past the test."""
    match = re.fullmatch(
        r"\$\{\{ github\.event_name == '([a-z_]+)' && '([a-z-]+)' \|\| '([a-z-]+)' \}\}",
        expression,
    )
    assert match, f"unexpected environment expression: {expression}"
    when, then, otherwise = match.groups()
    # ``x && 'a' || 'b'`` is 'a' when x holds, since a non-empty string is
    # truthy, and 'b' otherwise.
    return then if event == when else otherwise


@pytest.mark.parametrize(
    ("event", "environment"),
    [("release", "ghcr-release"), ("workflow_dispatch", "ghcr")],
)
def test_only_a_release_pushes_without_a_reviewer(event: str, environment: str) -> None:
    """A release pushes from ``ghcr-release``, whose only gate is the tag
    ruleset: only the release automation and admins may cut ``backend-v*``
    tags. A manual run can name any existing tag, old ones included, so it
    stays in the reviewed ``ghcr``."""
    job = _load(DOCKER)["jobs"]["build-and-push"]
    assert _environment_on(_environment(job), event) == environment


def test_no_other_job_can_push_from_the_unreviewed_environment() -> None:
    """``ghcr-release`` holds the push token with no reviewer in front of it,
    so the image publish job is the only one that may name it."""
    named = [
        f"{path.name}:{name}"
        for path in sorted(WORKFLOWS.glob("*.yml"))
        for name, job in _load(path)["jobs"].items()
        if "ghcr-release" in json.dumps(job.get("environment"))
    ]
    assert named == ["publish-docker.yml:build-and-push"]
    texts = [
        path.name
        for path in sorted(WORKFLOWS.glob("*.y*ml"))
        if "ghcr-release" in path.read_text()
    ]
    assert texts == ["publish-docker.yml"]


@pytest.mark.parametrize("path", [*NPM, *PYPI], ids=_ids)
def test_the_token_minting_job_runs_no_repository_code(path: Path) -> None:
    """Anything a build installs runs where it is built, never beside the
    credential: the job that can mint a registry token checks nothing out."""
    document = _load(path)
    for job in document["jobs"].values():
        if _permissions(document, job).get("id-token") == "write":
            assert not any(_is_checkout(step) for step in job["steps"])


@pytest.mark.parametrize("path", [*NPM, *PYPI], ids=_ids)
def test_the_tag_must_agree_with_the_manifest_on_every_trigger(path: Path) -> None:
    guards = [
        step
        for job in _load(path)["jobs"].values()
        for step in job.get("steps", [])
        if str(step.get("name", "")).startswith("The tag must agree with")
        or step.get("name") == "Every package must carry the tag's version"
    ]
    assert guards
    for step in guards:
        assert "if" not in step, "a manual run must be checked against its tag too"


def test_no_workflow_reads_a_stored_npm_token() -> None:
    found = [
        path.name
        for path in sorted(WORKFLOWS.glob("*.yml"))
        if "NPM_TOKEN" in path.read_text() or "NODE_AUTH_TOKEN" in path.read_text()
    ]
    assert found == []


@pytest.mark.parametrize("path", NPM, ids=_ids)
def test_npm_publishes_a_built_tarball_by_trusted_publishing(path: Path) -> None:
    document = _load(path)
    publish = document["jobs"]["publish"]
    assert _permissions(document, publish) == {"id-token": "write"}
    setup = next(
        step
        for step in publish["steps"]
        if "actions/setup-node@" in step.get("uses", "")
    )
    # Trusted publishing needs Node 22.14+ and npm 11.5.1+.
    assert int(str(setup["with"]["node-version"])) >= 24
    command = _step(path, "Publish")["run"]
    assert "npm publish" in command
    # npm reads `package/x.tgz` as a GitHub shorthand; only `./` makes it a file.
    assert "(./package/*.tgz)" in command, "publish the tarball the build job packed"
    assert "--ignore-scripts" in command


def _run(script: str, env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        cwd=cwd,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    ("npm_version", "oidc", "accepted"),
    [
        ("11.5.1", True, True),
        ("11.19.1", True, True),
        ("12.0.0", True, True),
        ("11.5.0", True, False),
        ("10.9.2", True, False),
        ("11.19.1", False, False),
    ],
)
def test_npm_publish_fails_early_without_what_trusted_publishing_needs(
    tmp_path: Path, npm_version: str, oidc: bool, accepted: bool
) -> None:
    binary = tmp_path / "bin"
    binary.mkdir()
    fake = binary / "npm"
    fake.write_text(f"#!/bin/sh\necho {npm_version}\n")
    fake.chmod(0o755)
    env = {"PATH": f"{binary}:{os.environ['PATH']}"}
    if oidc:
        env["ACTIONS_ID_TOKEN_REQUEST_URL"] = "https://token.example.invalid"
        env["ACTIONS_ID_TOKEN_REQUEST_TOKEN"] = "synthetic-request-token"
    for path in NPM:
        script = _step(path, "The publish credential must be obtainable")["run"]
        result = _run(script, env, tmp_path)
        assert (result.returncode == 0) is accepted, (
            path.name + result.stdout + result.stderr
        )


def test_every_moving_image_tag_waits_for_the_newest_release() -> None:
    """``vX.Y.Z`` names one release and is always pushed. ``vX.Y``, ``vX`` and
    ``latest`` move, so each is enabled only by the step that finds the newest
    release in its line."""
    inputs = _step(DOCKER, "Compute image tags")["with"]
    # metadata-action's default, latest=auto, adds latest to every stable
    # version tag by itself, whatever the gated entries below say.
    assert inputs.get("flavor", "").split() == ["latest=false"]
    entries = [line.strip() for line in inputs["tags"].splitlines() if line.strip()]
    gates = {
        "pattern={{major}}.{{minor}},": "enable=${{ steps.moving.outputs.minor }}",
        "pattern=v{{major}}.{{minor}},": "enable=${{ steps.moving.outputs.minor }}",
        "pattern={{major}},": "enable=${{ steps.moving.outputs.major }}",
        "pattern=v{{major}},": "enable=${{ steps.moving.outputs.major }}",
        "value=latest,": "enable=${{ steps.moving.outputs.latest == 'true' && ",
    }
    assert len(entries) == 8, entries
    for entry in entries:
        if "{{version}}" in entry:
            assert "enable=" not in entry, entry
            continue
        needed = [gate for key, gate in gates.items() if key in entry]
        assert len(needed) == 1, entry
        assert needed[0] in entry, entry


@pytest.mark.parametrize(
    ("tag", "latest", "major", "minor"),
    [
        ("v3.56.13", "true", "true", "true"),
        ("v3.56.12", "false", "false", "false"),
        ("v3.55.8", "false", "false", "true"),
        # 9 < 56: a text sort would make this the newest release of all.
        ("v3.9.0", "false", "false", "true"),
        ("v2.48.3", "false", "true", "true"),
        ("v3.57.0-rc.1", "false", "false", "false"),
    ],
)
def test_only_the_newest_release_moves_a_moving_tag(
    tmp_path: Path, tag: str, latest: str, major: str, minor: str
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "release")
    for name in (
        "backend-v2.48.2",
        "backend-v2.48.3",
        "backend-v3.9.0",
        "backend-v3.55.7",
        "backend-v3.55.8",
        "backend-v3.56.12",
        "backend-v3.56.13",
        # Newer, but a pre-release, another component or another scheme:
        # none of them takes a moving tag from v3.56.13.
        "backend-v3.57.0-rc.1",
        "plugin-v9.9.9",
        "v4.0.0",
    ):
        _git(repo, "tag", name)
    output = tmp_path / "github_output"
    output.touch()

    result = _run(
        _step(DOCKER, MOVING)["run"],
        {
            "PATH": os.environ["PATH"],
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "TAG": tag,
            "GITHUB_OUTPUT": str(output),
        },
        repo,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    moves = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert moves == {"latest": latest, "major": major, "minor": minor}
