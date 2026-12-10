"""Split a pull request's diff into what the reviewer reads and what it leaves out.

caura#2587, Dependabot's weekly update, had a 3,825,977-byte diff, all but about
4,000 bytes of it four uv.lock files, and the API refused the review as "Prompt
is too long". A generated lock file is not something the reviewer can judge line
by line, so its section is dropped before the diff reaches the model, and the
posted comment names every file dropped, in text written here and never by the
model.

The file names come from the pull request's author, so two rules hold:

- A section is dropped only when every path it names (old and new, from the
  ``diff --git`` line, the rename or copy lines and the ``---``/``+++`` lines)
  has a lock file's base name, and its header names its paths without
  ambiguity. A rename between a lock file and anything else, a lock name used
  as a directory, or a header this cannot read is kept and reviewed.
- A path reaches the comment only escaped: no control, format or bidi
  character, no backtick, inside a code span, capped in length.

Usage, the diff on stdin:
  claude_review_diff.py keep      the sections the reviewer reads, byte for byte
  claude_review_diff.py left-out  Markdown naming the sections dropped, or nothing
  claude_review_diff.py size      one sentence: the diff's size and largest files
"""

import re
import sys

LOCK_FILES = frozenset({"uv.lock", "package-lock.json"})
LISTED = 20
NAME_CAP = 200
_SECTION = re.compile(rb"^diff --git ", re.MULTILINE)
_ESCAPES = {
    "a": 7,
    "b": 8,
    "t": 9,
    "n": 10,
    "v": 11,
    "f": 12,
    "r": 13,
    '"': 34,
    "\\": 92,
}


def _unquote(text):
    """Read one C-quoted git path at the start of ``text``: (path, rest) or None."""
    if not text.startswith('"'):
        return None
    out = bytearray()
    i = 1
    while i < len(text):
        c = text[i]
        if c == '"':
            return out.decode("utf-8", "surrogateescape"), text[i + 1 :]
        if c != "\\":
            out += c.encode("utf-8", "surrogateescape")
            i += 1
            continue
        nxt = text[i + 1 : i + 2]
        if nxt in _ESCAPES:
            out.append(_ESCAPES[nxt])
            i += 2
        elif re.fullmatch("[0-3][0-7][0-7]", text[i + 1 : i + 4]):
            out.append(int(text[i + 1 : i + 4], 8))
            i += 4
        else:
            return None
    return None


def _path(text, prefix):
    """A whole ``---``/``+++``/rename field: the path without ``prefix``, or None."""
    # git ends a ---/+++ name that holds a space with a tab, quoted or not. A name
    # holding a tab is always quoted, so one trailing tab is never part of a name.
    quoted = _unquote(text)
    if quoted is not None:
        name, rest = quoted
        if rest not in ("", "\t"):
            return None
    else:
        name = text.removesuffix("\t")
    if not name.startswith(prefix):
        return None
    return name[len(prefix) :]


def _git_line(rest):
    """Both paths of a ``diff --git`` line, or None when they are ambiguous."""
    quoted = _unquote(rest)
    if quoted is not None:
        old, tail = quoted
        if not tail.startswith(" "):
            return None
        new = _path(tail[1:], "b/")
        if not old.startswith("a/") or new is None:
            return None
        return old[2:], new
    if '"' in rest:
        # An unquoted name never holds a quote, so the first one opens the new path.
        cut = rest.index('"')
        if cut < 1 or rest[cut - 1] != " ":
            return None
        old, new = _path(rest[: cut - 1], "a/"), _path(rest[cut:], "b/")
        return None if old is None or new is None else (old, new)
    # Unquoted on both sides: "a/P b/P" splits exactly only when both names are
    # the same, as they are unless the file was renamed or copied. Splitting at
    # the first " b/" misreads a path that holds one: for the file
    # "evil.py b/uv.lock" it would name "evil.py" and keep a lock file in review.
    half, odd = divmod(len(rest) - 5, 2)
    if odd or half < 1:
        return None
    old, sep, new = rest[2 : 2 + half], rest[2 + half : 5 + half], rest[5 + half :]
    if rest[:2] != "a/" or sep != " b/" or old != new:
        return None
    return old, new


class Section:
    def __init__(self, data):
        self.data = data
        self.added = self.removed = 0
        lines = data.split(b"\n")
        text = [line.decode("utf-8", "surrogateescape") for line in lines]
        header = text[0][len("diff --git ") :]
        self.names = set()
        self.moved = {}
        in_hunks = False
        for line in text[1:]:
            if line.startswith("@@"):
                in_hunks = True
            if in_hunks:
                if line.startswith("+"):
                    self.added += 1
                elif line.startswith("-"):
                    self.removed += 1
                continue
            for field, prefix in (("--- ", "a/"), ("+++ ", "b/")):
                if line.startswith(field) and line != field + "/dev/null":
                    self.names.add(_path(line[len(field) :], prefix))
            for kind in ("rename", "copy"):
                for end in ("from", "to"):
                    field = f"{kind} {end} "
                    if line.startswith(field):
                        self.moved[end] = _path(line[len(field) :], "")
                        self.names.add(self.moved[end])
        paths = _git_line(header)
        if paths is not None:
            self.names.update(paths)
        # Paths of different names on an unquoted line are named by its rename
        # or copy lines instead; without both, the section is not understood.
        self.understood = None not in self.names and (
            paths is not None or {"from", "to"} <= self.moved.keys()
        )
        self.old = self.moved.get("from") or (paths and paths[0])
        self.new = self.moved.get("to") or (paths and paths[1])
        self.label = header

    @property
    def lock_file(self):
        return (
            self.understood
            and bool(self.names)
            and all(name.rsplit("/", 1)[-1] in LOCK_FILES for name in self.names)
        )


def split(data):
    starts = [m.start() for m in _SECTION.finditer(data)]
    if not starts:
        return data, []
    ends = [*starts[1:], len(data)]
    return data[: starts[0]], [
        Section(data[s:e]) for s, e in zip(starts, ends, strict=True)
    ]


def shown(name):
    """A path as it may appear in a comment: escaped, capped, in a code span."""
    out = []
    for c in name:
        if c == "`":
            out.append("\\x60")
        elif c == "\\":
            out.append("\\\\")
        elif c.isprintable():
            out.append(c)
        elif ord(c) < 0x100:
            out.append(f"\\x{ord(c):02x}")
        else:
            out.append(f"\\u{ord(c):04x}")
    text = "".join(out)
    if len(text) > NAME_CAP:
        text = text[:NAME_CAP] + "…"
    return f"`{text}`"


def _title(section):
    if section.old and section.new and section.old != section.new:
        return f"{shown(section.old)} → {shown(section.new)}"
    return shown(section.new or section.old or section.label)


def keep(data):
    head, sections = split(data)
    kept = [s.data for s in sections if not s.lock_file]
    if sections and not kept:
        return b""
    return head + b"".join(kept)


def left_out(data):
    dropped = [s for s in split(data)[1] if s.lock_file]
    if not dropped:
        return ""
    total = sum(len(s.data) for s in dropped)
    lines = [
        f"**Not reviewed: {len(dropped)} generated lock "
        f"file{'s' if len(dropped) != 1 else ''}, {total:,} bytes of the diff.** "
        "Their sections were removed before the diff was sent to the model, so it "
        "did not read them. A change to a lock file needs a person or CI to check it.",
        "",
    ]
    for s in dropped[:LISTED]:
        lines.append(
            f"- {_title(s)}: {len(s.data):,} bytes, "
            f"{s.added:,} lines added and {s.removed:,} removed"
        )
    if len(dropped) > LISTED:
        rest = dropped[LISTED:]
        lines.append(
            f"- and {len(rest)} more, {sum(len(s.data) for s in rest):,} bytes"
        )
    return "\n".join(lines)


def size(data):
    sections = split(data)[1]
    sentence = f"The diff sent to the model was {len(data):,} bytes"
    if not sections:
        return sentence + "."
    largest = sorted(sections, key=lambda s: len(s.data), reverse=True)[:3]
    names = ", ".join(f"{_title(s)} ({len(s.data):,} bytes)" for s in largest)
    plural = "s" if len(sections) != 1 else ""
    return f"{sentence} across {len(sections)} file{plural}; the largest: {names}."


def main():
    command = sys.argv[1] if len(sys.argv) == 2 else None
    if command not in ("keep", "left-out", "size"):
        print("usage: claude_review_diff.py keep|left-out|size", file=sys.stderr)
        return 2
    data = sys.stdin.buffer.read()
    if command == "keep":
        sys.stdout.buffer.write(keep(data))
    else:
        text = left_out(data) if command == "left-out" else size(data)
        sys.stdout.buffer.write(text.encode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
