"""Tests for the review map: which diff lines a box covers, and when GitHub is told.

Run with:  uv run --with pytest --with pygments pytest explain-and-review-pr/scripts/test_review_map.py
"""

import json
import os
import subprocess
import threading
import urllib.error
import urllib.request

import pytest
import review_map as rm

FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
path = os.environ["FAKE_GITHUB"]
state = json.load(open(path))
args = sys.argv[1:]
fields = dict(a.split("=", 1) for a in args if "=" in a)
query = fields["query"]
if state.get("down"):
    sys.exit("gh: Something went wrong (HTTP 502)")
if query.startswith("mutation"):
    if fields["path"] in state.get("refuse", []):
        sys.exit("gh: Resource not accessible")
    on = " markFileAsViewed" in query
    state["log"].append([fields["path"], on])
    state["viewed"] = [p for p in state["viewed"] if p != fields["path"]] + ([fields["path"]] if on else [])
    json.dump(state, open(path, "w"))
    print(json.dumps({"data": {}}))
else:
    # Two files a page, so paging is covered.
    start = int(fields.get("after", 0))
    nodes = [{"path": p, "viewerViewedState": "VIEWED" if p in state["viewed"] else "UNVIEWED"}
             for p in state["files"]]
    pull = {"id": "PR1", "headRefOid": state["head"], "files": {
        "nodes": nodes[start:start + 2],
        "pageInfo": {"hasNextPage": start + 2 < len(nodes), "endCursor": str(start + 2)}}}
    print(json.dumps({"data": {"repository": {"pullRequest": pull}}}))
"""


class World:
    """A git repo with one change, a map of it, and a fake `gh`."""

    def __init__(self, tmp_path, monkeypatch):
        self.repo = tmp_path / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        lines = [f"line {n}" for n in range(1, 61)]
        self.write("a.py", lines)
        self.write("gone.txt", ["bye"])
        self.write("old name.txt", ["same", "text", "here"])
        self.commit()
        self.base = self.git("rev-parse", "HEAD").strip()
        lines[9] = "changed 10"
        lines[29] = "changed 30"
        del lines[49:52]
        self.write("a.py", lines)
        (self.repo / "gone.txt").unlink()
        (self.repo / "old name.txt").rename(self.repo / "new name.txt")
        self.write("b.md", ["new file", "++ looks like a header", "-- so does this"])
        self.commit()
        self.head = self.git("rev-parse", "HEAD").strip()

        self.github_file = tmp_path / "github.json"
        files = ["a.py", "b.md", "gone.txt", "new name.txt"]
        self.github(files=files, viewed=[], head=self.head, log=[])
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text(FAKE_GH)
        (bin_dir / "gh").chmod(0o755)
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("FAKE_GITHUB", str(self.github_file))

        self.map_path = tmp_path / "map.json"
        self.spec = {
            "pr": "https://github.com/o/r/pull/7",
            "title": "T",
            "base": self.base,
            "head": self.head,
            "decisions": {"D1": "A choice"},
            "boxes": [
                {"title": "Tens", "decisions": ["D1"], "boxes": [
                    {"title": "Ten", "refs": ["a.py:10"]},
                    {"title": "Thirty", "refs": ["a.py:28-31"]},
                ]},
                {"title": "Rest", "refs": ["a.py:old:50-52", "b.md", "gone.txt", "new name.txt"]},
            ],
        }

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        command = ["git", *identity, *args]
        return subprocess.run(command, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def write(self, name, lines):
        (self.repo / name).write_text("\n".join(lines) + "\n")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "c")

    def github(self, **changes):
        state = json.loads(self.github_file.read_text()) if self.github_file.exists() else {}
        self.github_file.write_text(json.dumps({**state, **changes}))

    @property
    def log(self):
        return json.loads(self.github_file.read_text())["log"]

    def review(self):
        def described(box):
            refs = [{"at": ref, "about": "What it does"} if isinstance(ref, str) else ref for ref in box.get("refs", [])]
            return {**box, "refs": refs, "boxes": [described(child) for child in box.get("boxes", [])]}

        boxes = [described(box) for box in self.spec["boxes"]]
        self.map_path.write_text(json.dumps({**self.spec, "boxes": boxes}))
        return rm.Review(self.map_path, str(self.repo))


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def keys(review, path):
    return [key for key, ref in review.map["refs"].items() if ref["path"] == path]


# --- What a box covers ----------------------------------------------------


def test_a_section_includes_the_lines_its_change_replaced(world):
    review = world.review()
    ref = review.map["refs"][keys(review, "a.py")[0]]
    rows = review.files["a.py"][ref["low"] : ref["high"] + 1]
    assert [row[0] + row[3] for row in rows] == ["-line 10", "+changed 10"]
    assert (ref["label"], ref["box"]) == ("10", "C1.1")


def test_removed_lines_can_be_a_section(world):
    review = world.review()
    assert review.map["refs"][keys(review, "a.py")[2]]["label"] == "50-52 (removed)"


def test_content_that_looks_like_a_diff_header_is_kept(world):
    rows = world.review().files["b.md"]
    assert [row[3] for row in rows] == ["new file", "++ looks like a header", "-- so does this"]


def test_renamed_and_deleted_files_are_listed_as_github_lists_them(world):
    assert sorted(world.review().files) == ["a.py", "b.md", "gone.txt", "new name.txt"]


def test_changes_in_no_box_are_offered_so_a_file_is_not_viewed_early(world):
    world.spec["boxes"][0]["boxes"].pop()
    review = world.review()
    other = review.map["boxes"][-1]
    assert other["title"] == rm.OTHER
    assert [review.map["refs"][key]["label"] for key in other["refs"]] == ["30"]


def test_every_problem_in_a_map_is_reported_at_once(world):
    world.spec["boxes"][0]["boxes"][0]["refs"] = ["a.py:1-3", "nope.py", "a.py:900", {"at": "a.py:10", "name": "n" * 40}]
    world.spec["boxes"][0]["decisions"] = ["D9"]
    world.spec["boxes"][1]["refs"].remove("b.md")
    with pytest.raises(rm.MapError) as error:
        world.review()
    text = str(error.value)
    for part in ("a.py:1-3", "nope.py", "a.py:900", "D9", "b.md: not on the map", "a.py:10: about must have", "the name has 40"):
        assert part in text


# --- Syntax colors --------------------------------------------------------


def test_a_changed_line_inside_a_long_string_is_colored_as_a_string():
    rows = [[" ", 1, 1, 'x = """'], ["-", 2, None, "if old"], ["+", None, 2, "if new"], [" ", 3, 3, '"""']]
    colored = rm.color_rows("a.py", rows)
    assert [row[3] for row in colored[1:3]] == [[["string", "if old"]], [["string", "if new"]]]


@pytest.mark.parametrize("path", ["a.py", "a.R", "a.js", "a.qmd", "a.json", "a.unknown", "Makefile"])
def test_coloring_never_changes_the_text(path):
    lines = ["", "\tdef f(x):  # é", "```{r}", "", "\ufeffodd \x0c text", '{"a": 1}', "  ", ""]
    rows = [["+", None, n, line] for n, line in enumerate(lines, 1)]
    assert ["".join(text for _, text in row[3]) for row in rm.color_rows(path, rows)] == lines


# --- When GitHub is told --------------------------------------------------


def test_a_file_is_viewed_only_when_all_its_sections_are(world):
    review = world.review()
    first, second, third = keys(review, "a.py")
    review.tick([first], True)
    review.tick([second], True)
    assert world.log == []
    review.tick([third], True)
    assert world.log == [["a.py", True]]


def test_clearing_one_section_unmarks_the_file_and_keeps_the_others(world):
    review = world.review()
    sections = keys(review, "a.py")
    review.tick(sections, True)
    result = review.tick(sections[:1], False)
    assert world.log == [["a.py", True], ["a.py", False]]
    assert result["ticked"] == sorted(sections[1:])


def test_a_refused_file_keeps_its_old_ticks_and_others_go_through(world):
    world.github(refuse=["b.md"])
    review = world.review()
    result = review.tick(keys(review, "b.md") + keys(review, "gone.txt"), True)
    assert result["ticked"] == keys(review, "gone.txt")
    assert "b.md was not marked on GitHub" in result["errors"][0]


def test_nothing_is_marked_after_new_commits(world):
    review = world.review()
    world.github(head="f" * 40)
    result = review.tick(keys(review, "b.md"), True)
    assert (result["ticked"], world.log) == ([], [])
    assert "new commits" in result["errors"][0]
    assert "new commits" in review.page()["problem"]


# --- Reopening the page ---------------------------------------------------


def test_part_viewed_files_keep_their_ticks_after_a_restart(world):
    review = world.review()
    first = keys(review, "a.py")[0]
    review.tick([first], True)
    assert world.review().page()["ticked"] == [first]


def test_status_counts_a_box_with_the_boxes_inside_it(world):
    review = world.review()
    review.tick(keys(review, "a.py")[:1], True)
    assert rm.status(review) == ["C1 1/2 Tens", "C1.1 1/1 Ten", "C1.2 0/1 Thirty", "C2 0/4 Rest"]


def test_github_decides_about_whole_files(world):
    review = world.review()
    review.tick(keys(review, "b.md"), True)
    world.github(viewed=["a.py", "new name.txt"])
    expected = sorted(keys(review, "a.py") + keys(review, "new name.txt"))
    assert world.review().page()["ticked"] == expected


def test_a_tick_does_not_survive_a_change_to_its_lines(world):
    review = world.review()
    review.tick(keys(review, "a.py")[:2], True)
    text = (world.repo / "a.py").read_text().replace("changed 10", "changed again")
    (world.repo / "a.py").write_text(text)
    world.commit()
    world.spec["head"] = world.git("rev-parse", "HEAD").strip()
    world.github(head=world.spec["head"])
    review = world.review()
    assert review.page()["ticked"] == [keys(review, "a.py")[1]]


def test_a_folder_inside_the_checkout_gives_the_same_map(world):
    world.review()
    (world.repo / "sub").mkdir()
    review = rm.Review(world.map_path, str(world.repo / "sub"))
    assert os.path.samefile(review.page()["root"], world.repo)
    assert review.files["b.md"]


def test_the_map_still_opens_when_github_is_down(world):
    world.github(down=True)
    page = world.review().page()
    assert page["boxes"] and "HTTP 502" in page["problem"]


# --- Server ---------------------------------------------------------------


def test_requests_without_the_token_are_refused(world):
    review = world.review()
    server = rm.make_server(review, "secret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/api/tick"
    body = json.dumps({"sections": keys(review, "b.md"), "on": True}).encode()
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(urllib.request.Request(url, data=body))
    assert (error.value.code, world.log) == (403, [])
    allowed = urllib.request.Request(url, data=body, headers={"X-Review-Token": "secret"})
    assert json.load(urllib.request.urlopen(allowed))["errors"] == []
    assert world.log == [["b.md", True]]
    server.shutdown()


def test_serve_reuses_a_running_page_and_stop_ends_it(world, capsys):
    world.review()
    try:
        rm.serve(world.map_path, str(world.repo), False)
        rm.serve(world.map_path, str(world.repo), False)
        first, second = capsys.readouterr().out.split()
        assert first == second
    finally:
        assert rm.call_running(world.map_path, "stop", "POST")


def test_a_restarted_page_keeps_its_link(world, capsys):
    world.review()
    for _ in range(2):
        try:
            rm.serve(world.map_path, str(world.repo), False)
        finally:
            assert rm.call_running(world.map_path, "stop", "POST")
            while rm.call_running(world.map_path, "ping", "GET"):
                pass
    first, second = capsys.readouterr().out.split()
    assert first == second
