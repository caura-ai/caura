"""The ``@claude`` review leaves generated lock files out, and says so itself.

caura#2587, Dependabot's weekly update, had a 3,825,977-byte diff, all but about
4,000 bytes of it four ``uv.lock`` files; the API refused the review as "Prompt
is too long", and the comment said only "HTTP 400". The review now drops a lock
file's section before the diff reaches the model, names every file it dropped in
text the script writes, and makes no model call when nothing is left.

The diffs below come from real ``git diff``, so the parser meets the headers git
actually writes for a quoted path, a rename, or a path holding " b/". File names
are the pull request author's: a section is dropped only when every path it names
is a lock file, and a name reaches the comment only escaped.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_review_credential_isolation import _framed, _review

pytestmark = pytest.mark.unit

FILTER = Path(__file__).resolve().parents[1] / ".github/scripts/claude_review_diff.py"
LOCK = "".join(
    f'[[package]]\nname = "pkg{i}"\nversion = "1.{i}.0"\n' for i in range(40)
)
LOCK_NEXT = LOCK.replace('version = "1.7.0"', 'version = "1.8.0"')
SOURCE = "".join(f"line {i}\n" for i in range(40))
SOURCE_NEXT = SOURCE.replace("line 7\n", "line seven\n")


def _git_diff(tmp_path: Path, before: dict, after: dict) -> bytes:
    """``git diff`` between two trees, as GitHub's diff API returns it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }

    def git(*args: str) -> bytes:
        return subprocess.run(
            [
                "git",
                *("-c", "core.hooksPath=/dev/null", "-c", "user.name=Test"),
                *(
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                ),
                *args,
            ],
            cwd=repo,
            env=env,
            check=True,
            capture_output=True,
        ).stdout

    git("init", "-q")
    for tree in (before, after):
        for path in repo.rglob("*"):
            if path.is_file() and ".git" not in path.relative_to(repo).parts:
                path.unlink()
        for name, content in tree.items():
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(
                content if isinstance(content, bytes) else content.encode()
            )
        git("add", "-A")
        git("commit", "-q", "--allow-empty", "-m", "tree")
    return git("diff", "-M", "--no-color", "--no-ext-diff", "HEAD~1", "HEAD")


def _filter(command: str, diff: bytes) -> str:
    return subprocess.run(
        [sys.executable, "-I", str(FILTER), command],
        input=diff,
        capture_output=True,
        check=True,
        timeout=20,
    ).stdout.decode()


@pytest.mark.parametrize(
    "before, after, dropped",
    [
        ({"core-api/uv.lock": LOCK}, {"core-api/uv.lock": LOCK_NEXT}, True),
        (
            {"plugin/package-lock.json": LOCK},
            {"plugin/package-lock.json": LOCK_NEXT},
            True,
        ),
        ({}, {"new-service/uv.lock": LOCK}, True),
        ({"old-service/uv.lock": LOCK}, {}, True),
        # Moved from one lock file to another: every path it names is a lock file.
        ({"a/uv.lock": LOCK}, {"b/uv.lock": LOCK}, True),
        # A rename to or from any other name is reviewed: the new file is not a lock.
        ({"uv.lock": LOCK}, {"evil.py": LOCK + "import os\n"}, False),
        ({"evil.py": LOCK}, {"uv.lock": LOCK + "x = 1\n"}, False),
        # The lock file's name as a directory, or inside a longer name.
        ({"uv.lock/evil.py": SOURCE}, {"uv.lock/evil.py": SOURCE_NEXT}, False),
        ({"x/uv.lock.py": SOURCE}, {"x/uv.lock.py": SOURCE_NEXT}, False),
        ({"x/my-uv.lock": SOURCE}, {"x/my-uv.lock": SOURCE_NEXT}, False),
        ({"x/UV.lock": SOURCE}, {"x/UV.lock": SOURCE_NEXT}, False),
        (
            {"x/package-lock.json.bak": SOURCE},
            {"x/package-lock.json.bak": SOURCE_NEXT},
            False,
        ),
        # A path holding " b/": "diff --git a/uv.lock b/evil.py b/uv.lock b/evil.py".
        # Split at the first " b/", its old path would read as "uv.lock".
        ({"uv.lock b/evil.py": SOURCE}, {"uv.lock b/evil.py": SOURCE_NEXT}, False),
        # The same as a binary file, whose section has no ---/+++ lines to fall back on.
        (
            {"uv.lock b/evil.bin": b"\0" + LOCK.encode()},
            {"uv.lock b/evil.bin": b"\0x"},
            False,
        ),
        # This one IS a file named uv.lock, in a directory named "evil.py b", and
        # split at the first " b/" its old path would read as "evil.py".
        ({"evil.py b/uv.lock": LOCK}, {"evil.py b/uv.lock": LOCK_NEXT}, True),
        # Quoted by git: a non-ASCII, a newline, a quote and a backslash in a directory.
        ({"café/uv.lock": LOCK}, {"café/uv.lock": LOCK_NEXT}, True),
        ({"x\ny/uv.lock": LOCK}, {"x\ny/uv.lock": LOCK_NEXT}, True),
        ({'q"b\\s/uv.lock': LOCK}, {'q"b\\s/uv.lock': LOCK_NEXT}, True),
        # Quoted and holding a space, which git ends with a tab after the quote.
        ({"é b/uv.lock": LOCK}, {"é b/uv.lock": LOCK_NEXT}, True),
        ({"é uv.lock b/evil.py": SOURCE}, {"é uv.lock b/evil.py": SOURCE_NEXT}, False),
        # ...and in the base name, which then is no lock file's.
        ({"x/uv.lock\nevil.py": SOURCE}, {"x/uv.lock\nevil.py": SOURCE_NEXT}, False),
    ],
)
def test_a_section_is_dropped_only_when_every_path_it_names_is_a_lock_file(
    tmp_path, before, after, dropped
):
    diff = _git_diff(tmp_path, before, after)
    assert diff.startswith(b"diff --git ")
    assert bool(_filter("left-out", diff)) is dropped
    assert (_filter("keep", diff) == "") is dropped
    if not dropped:
        assert _filter("keep", diff).encode() == diff


def test_lock_file_content_that_looks_like_a_header_stays_in_its_section(tmp_path):
    # Added lines "++ b/evil.py" and "diff --git ..." print as "+++ b/evil.py" and
    # "+diff --git ...": inside a hunk they are content, never a header or a new section.
    tricky = LOCK + "++ b/evil.py\n-- a/evil.py\ndiff --git a/evil.py b/evil.py\n"
    diff = _git_diff(tmp_path, {"uv.lock": LOCK}, {"uv.lock": tricky})
    assert b"\n+diff --git a/evil.py" in diff
    assert _filter("keep", diff) == ""
    assert "`uv.lock`" in _filter("left-out", diff)


def test_kept_sections_reach_the_model_byte_for_byte(tmp_path):
    before = {"a.py": SOURCE, "core-api/uv.lock": LOCK, "z.py": SOURCE}
    after = {"a.py": SOURCE_NEXT, "core-api/uv.lock": LOCK_NEXT, "z.py": SOURCE_NEXT}
    diff = _git_diff(tmp_path, before, after)
    sections = diff.split(b"diff --git ")[1:]
    assert len(sections) == 3
    kept = _filter("keep", diff).encode()
    assert kept == b"diff --git " + sections[0] + b"diff --git " + sections[2]


@pytest.mark.parametrize(
    "diff",
    [
        # Different names on an unquoted line, with no rename lines to say which.
        "diff --git a/x b/uv.lock\nindex 1..2 100644\n",
        "diff --git nonsense\n",
        "diff --git a/uv.lock b/uv.lock\n--- a/uv.lock\n+++ c/uv.lock\n",
    ],
)
def test_a_header_that_cannot_be_read_is_reviewed(diff):
    assert _filter("left-out", diff.encode()) == ""
    assert _filter("keep", diff.encode()) == diff


def test_a_hostile_name_reaches_the_comment_escaped(tmp_path):
    directory = "`@caura-ai/maintainers` <img src=x>\u202e\x1b[31m/" + "d" * 240
    diff = _git_diff(
        tmp_path, {f"{directory}/uv.lock": LOCK}, {f"{directory}/uv.lock": LOCK_NEXT}
    )
    notice = _filter("left-out", diff)
    item = notice.splitlines()[-1]
    assert item.startswith("- `")
    assert item.count("`") == 2, item
    assert "\\x60@caura-ai/maintainers\\x60" in item
    assert "\u202e" not in notice and "\x1b" not in notice
    assert "\\u202e\\x1b[31m" in item
    assert "…`" in item and len(item) < 300


def _lock_review(tmp_path, output, code=0, *, before, after):
    diff = _git_diff(tmp_path, before, after).decode()
    run = tmp_path / "run"
    run.mkdir()
    return diff, run, *_review(run, json.dumps(output), code=code, diff=diff)


def test_only_source_sections_reach_the_model_and_the_review_names_the_rest(
    tmp_path,
):
    diff, run, result, posted, _ = _lock_review(
        tmp_path,
        {"result": "Review body"},
        before={
            "src/app.py": SOURCE,
            "core-api/uv.lock": LOCK,
            "plugin/package-lock.json": LOCK,
        },
        after={
            "src/app.py": SOURCE_NEXT,
            "core-api/uv.lock": LOCK_NEXT,
            "plugin/package-lock.json": LOCK_NEXT,
        },
    )
    assert result.returncode == 0, result.stderr
    _, body, _ = _framed(run)
    assert body.startswith("diff --git a/src/app.py b/src/app.py\n")
    assert "uv.lock" not in body and "package-lock.json" not in body
    assert (
        "sections of generated lock files were removed"
        in (run / "model-args").read_text()
    )
    lock_bytes = {
        name: len(section)
        for section in diff.encode().split(b"diff --git ")[1:]
        for name in ("core-api/uv.lock", "plugin/package-lock.json")
        if section.startswith(f"a/{name} ".encode())
    }
    assert len(lock_bytes) == 2
    assert "**Not reviewed: 2 generated lock files" in posted
    for name, size in lock_bytes.items():
        assert f"- `{name}`: {size + len('diff --git '):,} bytes" in posted
    assert posted.index("Not reviewed") < posted.index("Review body")
    assert "Reviewed by `" in posted


def test_a_diff_without_lock_files_reaches_the_model_unchanged(tmp_path):
    diff, run, result, posted, _ = _lock_review(
        tmp_path,
        {"result": "Review body"},
        before={"src/app.py": SOURCE},
        after={"src/app.py": SOURCE_NEXT},
    )
    assert result.returncode == 0, result.stderr
    assert _framed(run)[1] == diff.rstrip("\n")
    assert "lock files" not in (run / "model-args").read_text()
    assert "Not reviewed" not in posted


def test_a_lock_only_diff_makes_no_model_call_and_says_nothing_was_reviewed(
    tmp_path,
):
    _, run, result, posted, _ = _lock_review(
        tmp_path,
        {"result": "**Claude Code Review** :white_check_mark: No issues found."},
        before={"core-api/uv.lock": LOCK, "core-worker/uv.lock": LOCK},
        after={"core-api/uv.lock": LOCK_NEXT, "core-worker/uv.lock": LOCK_NEXT},
    )
    assert result.returncode == 0, result.stderr
    assert not (run / "model-stdin").exists()
    assert not (run / "model-args").exists()
    assert "nothing was reviewed" in posted
    assert "no model was called" in posted
    assert "`core-api/uv.lock`" in posted and "`core-worker/uv.lock`" in posted
    assert "No issues found" not in posted
    # claude_pr_capture.sh treats a comment holding this as a review.
    assert "Reviewed by `" not in posted
    assert (run / "github-output").read_text() == "posted=true\n"


@pytest.mark.parametrize(
    "refusal",
    [
        "Prompt is too long",
        "API Error: 400 "
        + json.dumps(
            {
                "type": "error",
                "error": {
                    "type": "invalid_request_error",
                    "message": "prompt is too long: 1050000 tokens > 1000000 maximum",
                },
                "request_id": "req_011CTest",
            }
        ),
    ],
    ids=["cli-text", "api-message"],
)
@pytest.mark.parametrize("with_lock", [False, True], ids=["source-only", "with-lock"])
def test_a_prompt_too_long_comment_names_the_size_sent(tmp_path, refusal, with_lock):
    before = {"src/big.py": SOURCE * 50, "src/small.py": SOURCE}
    after = {"src/big.py": SOURCE_NEXT * 50, "src/small.py": SOURCE_NEXT}
    if with_lock:
        before["core-api/uv.lock"], after["core-api/uv.lock"] = LOCK, LOCK_NEXT
    output = {"subtype": "success", "is_error": True, "api_error_status": 400}
    output["result"] = refusal
    _, run, result, posted, _ = _lock_review(
        tmp_path, output, code=1, before=before, after=after
    )
    assert result.returncode == 1
    sent = _framed(run)[1].encode()
    assert "because the prompt is too long" in posted
    assert (
        f"The diff sent to the model was {len(sent):,} bytes across 2 files" in posted
    )
    assert posted.index("`src/big.py`") < posted.index("`src/small.py`")
    assert "HTTP 400" in posted
    assert ("**Not reviewed: 1 generated lock file," in posted) is with_lock


def test_any_other_refusal_keeps_its_comment(tmp_path):
    output = {"subtype": "success", "is_error": True, "api_error_status": 400}
    output["result"] = "Credit balance is too low"
    _, _, result, posted, _ = _lock_review(
        tmp_path,
        output,
        code=1,
        before={"src/app.py": SOURCE},
        after={"src/app.py": SOURCE_NEXT},
    )
    assert result.returncode == 1
    assert "The job log has the API's reason." in posted
    assert "too long" not in posted
