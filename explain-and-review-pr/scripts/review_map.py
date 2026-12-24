#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pygments"]
# ///
"""Serve a pull request as a map whose boxes open to the diff behind them.

    review_map.py check MAP --repo DIR   Check the map and list what it leaves out
    review_map.py serve MAP --repo DIR   Start the page in the background, print its URL
    review_map.py status MAP --repo DIR  List how much of each box is ticked
    review_map.py stop MAP               Stop the page

MAP is a JSON file:

    {
      "pr": "https://github.com/owner/repo/pull/12",
      "title": "The pull request's title",
      "base": "<commit or ref the pull request merges into>",
      "head": "<the pull request's head commit>",
      "decisions": {"D1": "The choice, as a statement"},
      "boxes": [
        {
          "title": "What this part does",
          "note": "One line of explanation",
          "decisions": ["D1"],
          "skim": true,
          "refs": [
            {"at": "src/a.py:10-42", "name": "load()", "about": "Retries once when the server is busy"},
            {"at": "src/a.py:old:7-9", "about": "Removes the old retry loop"},
            {"at": "docs/b.md", "about": "Documents the retry"}
          ],
          "boxes": []
        }
      ]
    }

A ref's `at` is a path (the whole file), `path:first-last` in the new version, or
`path:old:first-last` for removed lines. Its `name` is optional. Boxes get the IDs C1, C1.1, ... in order.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import pygments.lexers
    import pygments.util
    from pygments.token import Comment, Generic, Keyword, Name, Number, Operator, String
except ImportError:  # Diffs are shown without colors.
    pygments = None

TITLE_LIMIT = 70
NOTE_LIMIT = 180
NAME_LIMIT = 32
ABOUT_LIMIT = 60
IDLE_SECONDS = 12 * 60 * 60
OTHER = "Other changes"
# Uncovered changes this many rows apart or less become one section.
JOIN_ROWS = 8


class MapError(Exception):
    """A problem the person or agent running the map can fix."""


# --- Diff -----------------------------------------------------------------


def git(repo: str, *args: str) -> str:
    done = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if done.returncode:
        raise MapError(f"git {args[0]}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout.decode(errors="replace")


def parse_rows(diff: str) -> list[list]:
    """Rows of a full-context diff: [kind, old line, new line, text]."""
    rows: list[list] = []
    old = new = 0
    in_hunk = False
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@"):
            match = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
            assert match
            old, new = int(match[1]), int(match[2])
            in_hunk = True
        elif in_hunk and line[:1] in (" ", "+", "-"):
            kind, text = line[0], line[1:].rstrip("\r")
            rows.append([kind, None if kind == "+" else old, None if kind == "-" else new, text])
            old += kind != "+"
            new += kind != "-"
    return rows


def read_diff(repo: str, base: str, head: str) -> dict[str, list[list]]:
    """Each changed file's rows, by the path GitHub lists it under."""
    fork = git(repo, "merge-base", base, head).strip()
    names = git(repo, "diff", "--name-status", "-M", "-z", fork, head).split("\0")
    files: dict[str, list[list]] = {}
    i = 0
    while i < len(names) and names[i]:
        count = 2 if names[i][0] in "RC" else 1
        paths = names[i + 1 : i + 1 + count]
        i += 1 + count
        diff = git(
            repo, "--literal-pathspecs", "diff", "--no-color", "--no-ext-diff", "--no-textconv",
            "-M", "-U1000000", fork, head, "--", *paths,
        )
        files[paths[-1]] = parse_rows(diff)
    return files


# --- Syntax colors --------------------------------------------------------

# Lexers for file types that Pygments does not know by name.
LEXERS = {".qmd": "markdown", ".rmd": "markdown"}
# Coloring a longer file takes long enough to notice.
COLOR_LIMIT = 1_000_000


def color_class(token) -> str:
    """The page's class for a token, or "" for plain text."""
    for kinds, name in (
        ((Comment.Preproc, Comment.PreprocFile), "keyword"),
        ((Comment,), "comment"),
        ((String,), "string"),
        ((Number, Keyword.Constant), "number"),
        ((Keyword, Operator.Word, Generic.Heading, Generic.Subheading), "keyword"),
        ((Name.Function, Name.Class, Name.Decorator), "function"),
        ((Name.Builtin, Name.Tag, Name.Attribute), "builtin"),
    ):
        if any(token in kind for kind in kinds):
            return name
    return ""


def color_lines(path: str, lines: list[str]) -> list[list[list[str]]] | None:
    """Each line as [class, text] parts, or None when it can't be colored."""
    text = "\n".join(lines)
    if pygments is None or len(text) > COLOR_LIMIT:
        return None
    options = {"stripnl": False, "ensurenl": False}
    try:
        if name := LEXERS.get(Path(path).suffix.lower()):
            lexer = pygments.lexers.get_lexer_by_name(name, **options)
        else:
            lexer = pygments.lexers.get_lexer_for_filename(path, text, **options)
    except pygments.util.ClassNotFound:
        return None
    colored: list[list[list[str]]] = [[]]
    for token, value in lexer.get_tokens(text):
        name = color_class(token)
        for i, part in enumerate(value.split("\n")):
            if i:
                colored.append([])
            if part and colored[-1] and colored[-1][-1][0] == name:
                colored[-1][-1][1] += part
            elif part:
                colored[-1].append([name, part])
    # A lexer may normalize odd characters, and the diff must show the real text.
    if ["".join(part for _, part in line) for line in colored] != lines:
        return None
    return colored


def color_rows(path: str, rows: list[list]) -> list[list]:
    """``rows`` with their text as [class, text] parts.

    Each version of the file is colored whole, so a string or comment that
    starts above a change is still recognized in it.
    """
    result = [[*row[:3], [["", row[3]]]] for row in rows]
    for column, kinds in ((1, "-"), (2, "+ ")):
        side = [i for i, row in enumerate(rows) if row[column]]
        colored = color_lines(path, [rows[i][3] for i in side])
        for i, parts in zip(side, colored or []):
            if rows[i][0] in kinds:
                result[i][3] = parts
    return result


# --- Map ------------------------------------------------------------------

REF = re.compile(r"^(?P<path>.+?)(?::(?P<old>old:)?(?P<first>\d+)(?:-(?P<last>\d+))?)?$")


def find_section(ref: str, files: dict[str, list[list]]) -> tuple[str, int, int]:
    """The path and first and last row that ``ref`` names."""
    match = REF.match(ref)
    path = match["path"] if match else ref
    if match is None or path not in files:
        raise MapError(f"{ref}: the pull request does not change this file")
    rows = files[path]
    if match["first"] is None:
        return path, 0, len(rows) - 1
    first, last = int(match["first"]), int(match["last"] or match["first"])
    column = 1 if match["old"] else 2
    found = [i for i, row in enumerate(rows) if row[column] and first <= row[column] <= last]
    if not found or not any(rows[i][0] != " " for i in range(found[0], found[-1] + 1)):
        raise MapError(f"{ref}: nothing changes in these lines")
    low, high = found[0], found[-1]
    # The lines a change replaced belong to it.
    while low > 0 and rows[low - 1][0] == "-":
        low -= 1
    while high + 1 < len(rows) and rows[high + 1][0] == "-":
        high += 1
    return path, low, high


def section_label(rows: list[list], low: int, high: int) -> str:
    """The lines a section covers, or "" for a whole file."""
    if low == 0 and high >= len(rows) - 1:
        return ""
    for column, suffix in ((2, ""), (1, " (removed)")):
        lines = [row[column] for row in rows[low : high + 1] if row[column]]
        if lines:
            span = str(lines[0]) if lines[0] == lines[-1] else f"{lines[0]}-{lines[-1]}"
            return span + suffix
    return ""


def uncovered(rows: list[list], covered: set[int]) -> list[tuple[int, int]]:
    """Sections for the changed rows, other than blank ones, in no box."""
    groups: list[list[int]] = []
    for i, (kind, _, _, text) in enumerate(rows):
        if kind == " " or i in covered or not text.strip():
            continue
        if groups and i - groups[-1][1] <= JOIN_ROWS:
            groups[-1][1] = i
        else:
            groups.append([i, i])
    return [(low, high) for low, high in groups]


def build(spec: dict, files: dict[str, list[list]]) -> dict:
    """The map the page shows. Raises MapError with every problem found."""
    problems: list[str] = []
    refs: dict[str, dict] = {}
    covered: dict[str, set[int]] = {}
    decisions = spec.get("decisions", {})

    def add(path: str, low: int, high: int, box: str, title: str, name: str = "", about: str = "") -> str:
        rows = files[path]
        text = "\n".join(row[0] + row[3] for row in rows[low : high + 1])
        key = hashlib.sha256("\0".join((path, title, text)).encode()).hexdigest()[:16]
        while key in refs:
            key += "x"
        refs[key] = {
            "path": path, "low": low, "high": high, "box": box, "name": name, "about": about,
            "label": section_label(rows, low, high),
        }
        covered.setdefault(path, set()).update(range(low, high + 1))
        return key

    def walk(box: dict, id: str) -> dict:
        title, note = box.get("title", ""), box.get("note", "")
        if not title or len(title) > TITLE_LIMIT:
            problems.append(f"{id}: the title must have 1 to {TITLE_LIMIT} characters, not {len(title)}")
        if len(note) > NOTE_LIMIT:
            problems.append(f"{id}: the note has {len(note)} characters, more than {NOTE_LIMIT}")
        problems.extend(
            f"{id}: {name} is not in decisions" for name in box.get("decisions", []) if name not in decisions
        )
        if not box.get("refs") and not box.get("boxes"):
            problems.append(f"{id}: needs refs or boxes")
        keys, seen = [], set()
        for entry in box.get("refs", []):
            if not isinstance(entry, dict) or "at" not in entry:
                problems.append(f'{id}: {entry}: write each ref as {{"at": ..., "about": ...}}')
                continue
            ref, name, about = entry["at"], entry.get("name", ""), entry.get("about", "")
            if len(name) > NAME_LIMIT:
                problems.append(f"{id}: {ref}: the name has {len(name)} characters, more than {NAME_LIMIT}")
            if not about or len(about) > ABOUT_LIMIT:
                problems.append(f"{id}: {ref}: about must have 1 to {ABOUT_LIMIT} characters, not {len(about)}")
            try:
                section = find_section(ref, files)
            except MapError as error:
                problems.append(f"{id}: {error}")
                continue
            if section in seen:
                problems.append(f"{id}: {ref} is listed twice")
                continue
            seen.add(section)
            keys.append(add(*section, id, title, name, about))
        return {
            "id": id, "title": title, "note": note, "skim": bool(box.get("skim")),
            "decisions": box.get("decisions", []), "refs": keys,
            "boxes": [walk(child, f"{id}.{n}") for n, child in enumerate(box.get("boxes", []), 1)],
        }

    boxes = [walk(box, f"C{n}") for n, box in enumerate(spec.get("boxes", []), 1)]
    problems.extend(f"{path}: not on the map" for path in files if path not in covered)
    if problems:
        raise MapError("\n".join(problems))

    left = [
        add(path, low, high, "Other", OTHER)
        for path, rows in files.items()
        for low, high in uncovered(rows, covered[path])
    ]
    if left:
        boxes.append({
            "id": "Other", "title": OTHER, "note": "Changed lines that no box above covers.",
            "skim": False, "decisions": [], "refs": left, "boxes": [],
        })
    return {"boxes": boxes, "refs": refs, "decisions": decisions}


# --- GitHub ---------------------------------------------------------------


class GitHub:
    """The pull request's viewed files, through the `gh` login."""

    def __init__(self, url: str) -> None:
        match = re.match(r"^https://([^/]+)/([^/]+)/([^/]+)/pull/(\d+)", url)
        if match is None:
            raise MapError(f"pr: not a pull request URL: {url}")
        self.host, self.owner, self.name = match[1], match[2], match[3]
        self.number = int(match[4])
        self.url = match[0]

    def query(self, text: str, **variables: object) -> dict:
        command = ["gh", "api", "graphql", "--hostname", self.host, "-f", f"query={text}"]
        for name, value in variables.items():
            command += ["-F" if isinstance(value, int) else "-f", f"{name}={value}"]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise MapError(f"GitHub could not be reached: {error}") from error
        if done.returncode:
            reason = next((ln[4:] for ln in done.stderr.splitlines() if ln.startswith("gh: ")), done.stderr.strip())
            raise MapError(f"GitHub refused: {reason}")
        return json.loads(done.stdout)["data"]

    def pull(self, fields: str, **variables: object) -> dict:
        extra = ", $after: String" if "$after" in fields else ""
        text = (
            f"query($owner: String!, $name: String!, $number: Int!{extra}) {{"
            f" repository(owner: $owner, name: $name) {{ pullRequest(number: $number) {{ {fields} }} }} }}"
        )
        data = self.query(text, owner=self.owner, name=self.name, number=self.number, **variables)
        return data["repository"]["pullRequest"]

    def head(self) -> tuple[str, str]:
        pull = self.pull("id headRefOid")
        return pull["id"], pull["headRefOid"]

    def viewed(self) -> tuple[str, set[str]]:
        """The head commit, and the files marked viewed."""
        paths: set[str] = set()
        after: dict[str, object] = {}
        while True:
            pull = self.pull(
                "headRefOid files(first: 100, after: $after) {"
                " nodes { path viewerViewedState } pageInfo { hasNextPage endCursor } }",
                **after,
            )
            files = pull["files"]
            paths.update(f["path"] for f in files["nodes"] if f["viewerViewedState"] == "VIEWED")
            if not files["pageInfo"]["hasNextPage"]:
                return pull["headRefOid"], paths
            after = {"after": files["pageInfo"]["endCursor"]}

    def mark(self, pull_id: str, path: str, viewed: bool) -> None:
        name = "markFileAsViewed" if viewed else "unmarkFileAsViewed"
        self.query(
            f"mutation($id: ID!, $path: String!) {{ {name}(input: {{pullRequestId: $id, path: $path}})"
            " { clientMutationId } }",
            id=pull_id, path=path,
        )


# --- Review state ---------------------------------------------------------


class Review:
    """One map, which of its sections are ticked, and GitHub's view of its files."""

    def __init__(self, map_path: Path, repo: str) -> None:
        self.map_path = map_path
        # Git reads a diff's paths from the folder it runs in, and lists them from the top one.
        self.repo = git(repo, "rev-parse", "--show-toplevel").strip()
        self.state_path = map_path.with_suffix(".viewed.json")
        self.lock = threading.Lock()
        self.stamp = 0
        self.ticked: set[str] = set()
        if self.state_path.exists():
            self.ticked = set(json.loads(self.state_path.read_text()))
        self.load()

    def load(self) -> None:
        """Read the map again when its file has changed."""
        stamp = self.map_path.stat().st_mtime_ns
        if stamp == self.stamp:
            return
        try:
            spec = json.loads(self.map_path.read_text())
        except json.JSONDecodeError as error:
            raise MapError(f"{self.map_path}: {error}") from error
        if missing := [key for key in ("pr", "title", "base", "head", "boxes") if not spec.get(key)]:
            raise MapError(f"the map needs {', '.join(missing)}")
        github = GitHub(spec["pr"])
        head = git(self.repo, "rev-parse", "--verify", spec["head"] + "^{commit}").strip()
        files = read_diff(self.repo, spec["base"], head)
        built = build(spec, files)
        self.spec, self.github, self.head, self.files, self.map = spec, github, head, files, built
        self.stamp = stamp

    def sections(self, path: str) -> set[str]:
        return {key for key, ref in self.map["refs"].items() if ref["path"] == path}

    def save(self) -> None:
        self.state_path.write_text(json.dumps(sorted(self.ticked)))

    def page(self) -> dict:
        """Everything the page shows, with ticks brought in line with GitHub."""
        with self.lock:
            self.load()
            problem = ""
            try:
                head, viewed = self.github.viewed()
            except MapError as error:
                problem = f"{error}. Ticks are kept, but no file can be marked viewed."
            else:
                for path in self.files:
                    keys = self.sections(path)
                    if path in viewed:
                        self.ticked |= keys
                    elif keys <= self.ticked:
                        self.ticked -= keys
                self.save()
                if head != self.head:
                    problem = (
                        "The pull request has new commits that this map does not show, so no file"
                        " can be marked viewed. Ask for an updated map."
                    )
            return {
                **self.map,
                "title": self.spec["title"],
                "number": self.github.number,
                "url": self.github.url,
                "root": self.repo,
                "files": {
                    path: {
                        "added": sum(row[0] == "+" for row in rows),
                        "removed": sum(row[0] == "-" for row in rows),
                        "url": f"{self.github.url}/files#diff-{hashlib.sha256(path.encode()).hexdigest()}",
                    }
                    for path, rows in self.files.items()
                },
                "ticked": sorted(self.ticked & self.map["refs"].keys()),
                "problem": problem,
            }

    def tick(self, keys: list[str], on: bool) -> dict:
        """Tick or clear sections, and tell GitHub about files that change state."""
        with self.lock:
            refs = self.map["refs"]
            if unknown := [key for key in keys if key not in refs]:
                raise MapError(f"The map has changed. Reload the page. ({len(unknown)} sections not found)")
            by_path: dict[str, set[str]] = {}
            for key in keys:
                by_path.setdefault(refs[key]["path"], set()).add(key)
            errors: list[str] = []
            pull: tuple[str, str] | None = None
            for path, changed in by_path.items():
                sections = self.sections(path)
                before = self.ticked & sections
                after = before | changed if on else before - changed
                was, now = before == sections, after == sections
                if was != now:
                    try:
                        pull = pull or self.github.head()
                        if now and pull[1] != self.head:
                            raise MapError("The pull request has new commits that this map does not show")
                        self.github.mark(pull[0], path, now)
                    except MapError as error:
                        errors.append(f"{path} was not {'marked' if now else 'unmarked'} on GitHub. {error}")
                        continue
                self.ticked = (self.ticked - sections) | after
            self.save()
            return {"ticked": sorted(self.ticked & refs.keys()), "errors": errors}


# --- Server ---------------------------------------------------------------


def make_server(review: Review, token: str, port: int = 0) -> ThreadingHTTPServer:
    page = Path(__file__).with_name("review_map.html")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

        def reply(self, status: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def answer(self, make) -> None:
            self.server.last_used = time.monotonic()
            given = self.headers.get("X-Review-Token", "")
            if not secrets.compare_digest(given.encode(), token.encode()):
                self.reply(403, b'{"error": "Open the page from the link you were given."}')
                return
            try:
                status, body = 200, make()
            except MapError as error:
                status, body = 409, {"error": str(error)}
            except (KeyError, ValueError, TypeError) as error:
                status, body = 400, {"error": f"Bad request: {error!r}"}
            self.reply(status, json.dumps(body).encode())

        def do_GET(self) -> None:
            url = urllib.parse.urlsplit(self.path)
            if url.path == "/":
                self.reply(200, page.read_bytes(), "text/html")
            elif url.path == "/api/map":
                self.answer(review.page)
            elif url.path == "/api/file":
                path = urllib.parse.parse_qs(url.query).get("path", [""])[0]
                self.answer(lambda: color_rows(path, review.files[path]))
            elif url.path == "/api/ping":
                self.answer(lambda: "ok")
            else:
                self.reply(404, b"{}")

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path == "/api/tick":
                def tick() -> dict:
                    asked = json.loads(body)
                    return review.tick(asked["sections"], asked["on"] is True)

                self.answer(tick)
            elif self.path == "/api/stop":
                def stop() -> str:
                    # After a moment, so that this answer is sent first.
                    threading.Timer(0.2, self.server.shutdown).start()
                    return "ok"

                self.answer(stop)
            else:
                self.reply(404, b"{}")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.last_used = time.monotonic()
    return server


def run_server(map_path: Path, repo: str) -> None:
    """The background process: serve until stopped or idle."""
    review = Review(map_path, repo)
    record = map_path.with_suffix(".server.json")
    # The last page's address is used again, so that a tab left open still works.
    try:
        last = json.loads(record.read_text())
        token = last["token"]
        server = make_server(review, token, urllib.parse.urlsplit(last["address"]).port)
    except (OSError, ValueError, KeyError):
        token = secrets.token_urlsafe(24)
        server = make_server(review, token)
    address = f"http://127.0.0.1:{server.server_address[1]}"
    descriptor = os.open(record, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as file:
        json.dump({"address": address, "token": token}, file)

    def watch() -> None:
        while time.monotonic() - server.last_used < IDLE_SECONDS:
            time.sleep(60)
        server.shutdown()

    threading.Thread(target=watch, daemon=True).start()
    server.serve_forever()
    server.server_close()


def call_running(map_path: Path, action: str, method: str) -> dict | None:
    """Ask the map's running page something. None when none is running."""
    try:
        record = json.loads(map_path.with_suffix(".server.json").read_text())
        request = urllib.request.Request(
            f"{record['address']}/api/{action}", method=method, headers={"X-Review-Token": record["token"]}
        )
        if json.loads(urllib.request.urlopen(request, timeout=5).read()) != "ok":
            return None
    except (OSError, http.client.HTTPException, ValueError, KeyError):
        return None
    return record


def serve(map_path: Path, repo: str, open_browser: bool) -> None:
    Review(map_path, repo)  # Reports a bad map here rather than in the background.
    record = call_running(map_path, "ping", "GET")
    if record is None:
        with map_path.with_suffix(".server.log").open("w") as log:
            process = subprocess.Popen(
                [sys.executable, __file__, "_run", str(map_path), "--repo", repo],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
            )
        for _ in range(100):
            time.sleep(0.1)
            if record := call_running(map_path, "ping", "GET"):
                break
            if process.poll() is not None:
                break
        if record is None:
            raise MapError(f"the page did not start; see {map_path.with_suffix('.server.log')}")
    url = f"{record['address']}/#{record['token']}"
    print(url)
    if open_browser:
        webbrowser.open(url)


def status(review: Review) -> list[str]:
    """How many sections of each box are ticked, one line a box."""
    lines = []

    def walk(box: dict) -> list[str]:
        spot = len(lines)
        keys = box["refs"] + [key for child in box["boxes"] for key in walk(child)]
        done = sum(key in review.ticked for key in keys)
        lines.insert(spot, f"{box['id']} {done}/{len(keys)} {box['title']}")
        return keys

    for box in review.map["boxes"]:
        walk(box)
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "serve", "status", "stop", "_run"], metavar="check|serve|status|stop")
    parser.add_argument("map", type=Path)
    parser.add_argument("--repo", default=".", help="a checkout that has the pull request's commits")
    parser.add_argument("--open", action="store_true", help="also open the page in the default browser")
    options = parser.parse_args()
    map_path = options.map.resolve()
    repo = str(Path(options.repo).resolve())
    try:
        if options.command == "stop":
            print("Stopped." if call_running(map_path, "stop", "POST") else "It was not running.")
        elif options.command == "serve":
            serve(map_path, repo, options.open)
        elif options.command == "_run":
            run_server(map_path, repo)
        elif options.command == "status":
            print("\n".join(status(Review(map_path, repo))))
        else:
            review = Review(map_path, repo)
            refs = review.map["refs"].values()
            print(f"{len(review.files)} files in {len(refs)} sections.")
            for ref in refs:
                if ref["box"] == "Other":
                    print(f"In no box: {ref['path']}:{ref['label']}")
    except (MapError, FileNotFoundError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
