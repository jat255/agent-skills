"""Tests for the standup dashboard's pure parsing/partitioning/formatting logic.

Run with:  uv run --with pytest pytest scripts/test_standup.py
"""

import json
import sys

import standup as s


# --- Fixtures -------------------------------------------------------------


def _search_payload(*items, total=None):
    """Build a GitHub search/issues API response body."""
    return json.dumps({"total_count": total if total is not None else len(items), "items": list(items)})


def _search_item(org, repo, number, title="T", login="jat255", kind="pull"):
    return {
        "title": title,
        "html_url": f"https://github.com/{org}/{repo}/{kind}/{number}",
        "number": number,
        "user": {"login": login},
        "created_at": "2026-08-11T00:00:00Z",
        "updated_at": "2026-08-17T00:00:00Z",
    }


def _notification(org, repo, number, subject_type="PullRequest", reason="mention", api_kind="pulls"):
    return {
        "reason": reason,
        "updated_at": "2026-08-18T00:00:00Z",
        "repository": {"full_name": f"{org}/{repo}"},
        "subject": {
            "title": "N",
            "type": subject_type,
            "url": f"https://api.github.com/repos/{org}/{repo}/{api_kind}/{number}",
        },
    }


# --- Search query construction -------------------------------------------


def test_search_query_ors_all_orgs():
    q = s._search_query("author", "jat255", ("posit-dev", "rstudio", "hyperspy"), None, False)
    assert "org:posit-dev" in q and "org:rstudio" in q and "org:hyperspy" in q
    assert "is:pr" in q and "is:open" in q and "author:jat255" in q


def test_search_query_pr_modes_exclude_drafts_by_default():
    assert "draft:false" in s._search_query("review", "u", ("o",), None, False)
    assert "draft:false" not in s._search_query("review", "u", ("o",), None, True)


def test_search_query_issue_modes_never_mention_drafts():
    for mode in ("assigned-issue", "authored-issue"):
        q = s._search_query(mode, "u", ("o",), None, False)
        assert "is:issue" in q
        assert "draft" not in q


def test_search_query_issue_modes_use_distinct_qualifiers():
    assert "assignee:u" in s._search_query("assigned-issue", "u", ("o",), None, False)
    assert "author:u" in s._search_query("authored-issue", "u", ("o",), None, False)


def test_bare_repo_filter_expands_across_orgs_and_drops_org_quals():
    q = s._search_query("author", "u", ("posit-dev", "rstudio"), "py-shiny", False)
    assert "repo:posit-dev/py-shiny" in q
    assert "repo:rstudio/py-shiny" in q
    assert "org:" not in q


def test_qualified_repo_filter_is_used_verbatim():
    q = s._search_query("author", "u", ("posit-dev", "rstudio"), "hyperspy/exspy", False)
    assert "repo:hyperspy/exspy" in q
    assert "repo:posit-dev/hyperspy/exspy" not in q
    assert "org:" not in q


def test_build_cmd_forces_get_and_caps_page_size():
    cmd = s._build_gh_search_cmd("author", "u", ("o",), limit=5000)
    assert cmd[:3] == ["gh", "api", "search/issues"]
    assert "-X" in cmd and cmd[cmd.index("-X") + 1] == "GET"
    assert f"per_page={s._SEARCH_PAGE_MAX}" in cmd


def test_notifications_cmd_forces_get():
    # -f without -X GET makes gh POST, which 404s on this endpoint.
    cmd = s._build_gh_notifications_cmd(50)
    assert cmd[:3] == ["gh", "api", "notifications"]
    assert "-X" in cmd and cmd[cmd.index("-X") + 1] == "GET"


# --- Search result parsing -----------------------------------------------


def test_parse_search_results_extracts_org_and_repo():
    raw = _search_payload(_search_item("posit-dev", "py-shiny", 1))
    item = s._parse_search_results(raw, "author")["items"][0]
    assert item["org"] == "posit-dev"
    assert item["repo"] == "py-shiny"
    assert item["number"] == 1


def test_parse_search_results_maps_known_logins_to_display_names():
    raw = _search_payload(_search_item("posit-dev", "r", 1, login="jat255"))
    assert s._parse_search_results(raw, "review")["items"][0]["author"] == "Joshua Taillon"


def test_parse_search_results_falls_back_to_login_for_unknown_users():
    raw = _search_payload(_search_item("hyperspy", "r", 1, login="nobody-known"))
    assert s._parse_search_results(raw, "review")["items"][0]["author"] == "nobody-known"


def test_parse_search_results_flags_truncation_at_the_api_cap():
    assert s._parse_search_results(_search_payload(_search_item("o", "r", 1), total=250), "author")["truncated"]
    assert not s._parse_search_results(_search_payload(_search_item("o", "r", 1)), "author")["truncated"]


def test_parse_search_results_survives_malformed_json():
    out = s._parse_search_results("not json", "author")
    assert out["items"] == []


# --- Org partitioning ----------------------------------------------------


def test_partition_matches_orgs_case_insensitively():
    items = [
        {"org": "posit-dev"},
        {"org": "Posit-Dev"},
        {"org": "hyperspy"},
        {"org": "tidyverse"},
    ]
    assert len(s._partition(items, ("posit-dev",))) == 2
    assert len(s._partition(items, ("hyperspy",))) == 1


def test_partition_excludes_everything_for_an_empty_org_tier():
    assert s._partition([{"org": "hyperspy"}], ()) == []


# --- Assigned / authored issue union ------------------------------------


def test_union_issues_dedupes_and_merges_roles():
    both = _search_item("posit-dev", "r", 5, kind="issues")
    assigned = s._parse_search_results(_search_payload(both), "assigned-issue")["items"]
    authored = s._parse_search_results(_search_payload(both), "authored-issue")["items"]
    merged = s._union_issues(assigned, authored)
    assert len(merged) == 1
    assert merged[0]["roles"] == ["Assigned", "Authored"]


def test_union_issues_keeps_single_role_items_separate():
    a = s._parse_search_results(_search_payload(_search_item("posit-dev", "r", 1, kind="issues")), "assigned-issue")["items"]
    b = s._parse_search_results(_search_payload(_search_item("posit-dev", "r", 2, kind="issues")), "authored-issue")["items"]
    merged = s._union_issues(a, b)
    assert [m["roles"] for m in merged] == [["Assigned"], ["Authored"]]


def test_union_issues_sorts_oldest_first():
    old = _search_item("posit-dev", "r", 1, kind="issues")
    new = _search_item("posit-dev", "r", 2, kind="issues")
    new["created_at"] = "2026-08-17T00:00:00Z"
    items = s._parse_search_results(_search_payload(old, new), "assigned-issue")["items"]
    assert [i["number"] for i in s._union_issues(items, [])] == [1, 2]


# --- Notification correlation -------------------------------------------


def test_notification_key_normalizes_pulls_to_match_search_urls():
    notif_key = s._notification_key("https://api.github.com/repos/posit-dev/py-shiny/pulls/169")
    item = s._parse_search_results(_search_payload(_search_item("posit-dev", "py-shiny", 169)), "author")["items"][0]
    # Search says /pull/169, notifications say /pulls/169; keys must still match.
    assert notif_key == s._item_key(item)


def test_notification_key_is_case_insensitive():
    assert s._notification_key(
        "https://api.github.com/repos/Posit-Dev/Py-Shiny/issues/3"
    ) == s._notification_key("https://api.github.com/repos/posit-dev/py-shiny/issues/3")


def test_notification_key_is_none_for_numberless_subjects():
    assert s._notification_key("https://api.github.com/repos/o/r/releases/372559641") is None


def test_parse_notifications_drops_non_issue_pr_types():
    raw = json.dumps(
        [
            _notification("hyperspy", "exspy", 169),
            _notification("elabftw", "elabftw", 0, subject_type="Release", api_kind="releases"),
            _notification("posit-dev", "r", 7, subject_type="Discussion", api_kind="discussions"),
        ]
    )
    parsed = s._parse_notifications(raw)
    assert [n["repo"] for n in parsed] == ["exspy"]


def test_parse_notifications_builds_browser_urls():
    pr = s._parse_notifications(json.dumps([_notification("hyperspy", "exspy", 169)]))[0]
    issue = s._parse_notifications(
        json.dumps([_notification("tidyverse", "data-dict", 137, subject_type="Issue", api_kind="issues")])
    )[0]
    assert pr["url"] == "https://github.com/hyperspy/exspy/pull/169"
    assert issue["url"] == "https://github.com/tidyverse/data-dict/issues/137"


def test_parse_notifications_survives_malformed_json():
    assert s._parse_notifications("{{{") == []


def test_annotate_marks_matching_items_and_reports_matched_keys():
    items = s._parse_search_results(_search_payload(_search_item("hyperspy", "exspy", 169)), "author")["items"]
    notifs = s._parse_notifications(json.dumps([_notification("hyperspy", "exspy", 169, reason="mention")]))
    matched = s._annotate_new_activity(items, notifs)
    assert items[0]["new_activity"] == "mention"
    assert matched == {s._item_key(items[0])}


def test_annotate_leaves_unrelated_items_untouched():
    items = s._parse_search_results(_search_payload(_search_item("posit-dev", "py-shiny", 1)), "author")["items"]
    notifs = s._parse_notifications(json.dumps([_notification("hyperspy", "exspy", 169)]))
    assert s._annotate_new_activity(items, notifs) == set()
    assert items[0].get("new_activity") is None


# --- Notification tiering ------------------------------------------------


def test_unmatched_notifications_split_into_primary_side_and_other():
    notifs = s._parse_notifications(
        json.dumps(
            [
                _notification("posit-dev", "py-shiny", 1),
                _notification("hyperspy", "exspy", 2),
                _notification("tidyverse", "data-dict", 3, subject_type="Issue", api_kind="issues"),
            ]
        )
    )
    groups = s._group_unmatched(notifs, set(), ("posit-dev", "rstudio"), ("hyperspy",))
    assert [n["org"] for n in groups["primary"]] == ["posit-dev"]
    assert [n["org"] for n in groups["side"]] == ["hyperspy"]
    assert [n["org"] for n in groups["other"]] == ["tidyverse"]


def test_matched_notifications_are_excluded_from_unmatched_groups():
    notifs = s._parse_notifications(json.dumps([_notification("posit-dev", "py-shiny", 1)]))
    groups = s._group_unmatched(notifs, {("posit-dev", "py-shiny", 1)}, ("posit-dev",), ())
    assert groups["primary"] == []


# --- Markdown formatting -------------------------------------------------


def test_review_entry_is_three_lines_with_author():
    items = s._parse_search_results(_search_payload(_search_item("posit-dev", "r", 1, title="Fix it")), "review")["items"]
    lines = s._format_item_lines(items[0], 1, "review")
    assert len(lines) == 3
    assert lines[0] == "1. https://github.com/posit-dev/r/pull/1"
    assert lines[1] == "   Fix it"
    assert lines[2].startswith("   Author: Joshua Taillon | Age:")


def test_authored_entry_omits_author():
    items = s._parse_search_results(_search_payload(_search_item("posit-dev", "r", 1)), "author")["items"]
    assert "Author:" not in s._format_item_lines(items[0], 1, "author")[2]


def test_issue_entry_shows_merged_roles():
    both = _search_item("posit-dev", "r", 5, kind="issues")
    merged = s._union_issues(
        s._parse_search_results(_search_payload(both), "assigned-issue")["items"],
        s._parse_search_results(_search_payload(both), "authored-issue")["items"],
    )
    assert s._format_item_lines(merged[0], 1, "issue")[2].startswith("   Assigned, authored | Age:")


def test_new_activity_marker_stays_on_the_meta_line():
    items = s._parse_search_results(_search_payload(_search_item("hyperspy", "exspy", 169)), "author")["items"]
    s._annotate_new_activity(items, s._parse_notifications(json.dumps([_notification("hyperspy", "exspy", 169)])))
    lines = s._format_item_lines(items[0], 1, "author")
    assert len(lines) == 3, "entries must stay 3 lines regardless of annotation"
    assert lines[2].startswith("   * new (mention) | Age:")


def test_notification_entry_shows_type_and_reason():
    notif = s._parse_notifications(json.dumps([_notification("hyperspy", "exspy", 169, reason="mention")]))[0]
    lines = s._format_item_lines(notif, 1, "notification")
    assert len(lines) == 3
    assert lines[2].startswith("   PullRequest | Reason: mention | Updated:")


def test_section_header_counts_listed_items_not_api_total():
    data = s._parse_search_results(_search_payload(_search_item("posit-dev", "r", 1), total=250), "author")
    out = "\n".join(s._format_section_markdown(data["items"], "Your Open PRs", "author"))
    assert out.startswith("## Your Open PRs (1)")


def test_empty_sections_render_a_placeholder_per_mode():
    assert "_No PRs awaiting your review._" in "\n".join(s._format_section_markdown([], "H", "review"))
    assert "_No open authored PRs._" in "\n".join(s._format_section_markdown([], "H", "author"))
    assert "_No open issues._" in "\n".join(s._format_section_markdown([], "H", "issue"))
    assert "_No unread activity._" in "\n".join(s._format_section_markdown([], "H", "notification"))


def test_section_level_controls_heading_depth():
    out = s._format_section_markdown([], "Issues", "issue", level=3)
    assert out[0].startswith("### Issues")


# --- Dashboard assembly --------------------------------------------------


def _sections(**kw):
    base = {
        "review": [],
        "issues": [],
        "authored": [],
        "side_review": [],
        "side_issues": [],
        "side_authored": [],
        "new_primary": [],
        "new_side": [],
        "new_other": None,
        "truncated": [],
    }
    base.update(kw)
    return base


def test_dashboard_orders_new_activity_before_the_work_sections():
    md = s.format_dashboard_markdown(
        _sections(
            new_primary=s._parse_notifications(json.dumps([_notification("posit-dev", "r", 1)])),
            review=s._parse_search_results(_search_payload(_search_item("posit-dev", "r", 2)), "review")["items"],
        )
    )
    assert md.index("## New Activity (1)") < md.index("## PRs Awaiting Your Review")


def test_side_project_section_nests_its_subsections():
    md = s.format_dashboard_markdown(
        _sections(side_authored=s._parse_search_results(_search_payload(_search_item("hyperspy", "rosettasciio", 9)), "author")["items"])
    )
    assert "## Side Projects" in md
    assert "### Your Open PRs" in md


def test_side_project_section_is_omitted_when_entirely_empty():
    assert "Side Projects" not in s.format_dashboard_markdown(_sections())


def test_other_orgs_section_appears_only_when_requested():
    notifs = s._parse_notifications(json.dumps([_notification("tidyverse", "d", 1, subject_type="Issue", api_kind="issues")]))
    assert "Other Orgs" not in s.format_dashboard_markdown(_sections(new_other=None))
    assert "## New Activity - Other Orgs (1)" in s.format_dashboard_markdown(_sections(new_other=notifs))


def test_json_output_keys_sections_by_name():
    data = json.loads(
        s.format_dashboard_json(
            _sections(authored=s._parse_search_results(_search_payload(_search_item("posit-dev", "r", 1)), "author")["items"])
        )
    )
    assert data["sections"]["authored"]["total"] == 1
    assert data["sections"]["authored"]["items"][0]["number"] == 1
    assert "generated_at" in data


def test_side_projects_are_off_unless_asked_for():
    argv = sys.argv
    try:
        sys.argv = ["standup.py"]
        assert s.parse_args().side_projects is False
        sys.argv = ["standup.py", "--side-projects"]
        assert s.parse_args().side_projects is True
    finally:
        sys.argv = argv


def test_json_omits_side_sections_when_side_projects_are_off():
    data = json.loads(
        s.format_dashboard_json(_sections(side_review=None, side_issues=None, side_authored=None, new_side=None))
    )
    assert [key for key in data["sections"] if "side" in key] == []


def test_has_data_is_false_only_when_every_section_is_empty():
    assert not s._has_data(_sections())
    assert s._has_data(_sections(new_side=[{"org": "hyperspy"}]))


# =========================================================================
# Weekly summary mode
# =========================================================================

import datetime as _dt


def _merged_item(org, repo, number, merged="2026-08-12T17:48:42Z", login="jat255"):
    item = _search_item(org, repo, number, login=login)
    item["closed_at"] = merged
    item["pull_request"] = {"merged_at": merged}
    return item


def _closed_issue_item(org, repo, number, closed="2026-08-14T10:00:00Z"):
    item = _search_item(org, repo, number, kind="issues")
    item["closed_at"] = closed
    return item


def _review(login, submitted):
    return {"user": {"login": login}, "submitted_at": submitted}


# --- Window arithmetic ---------------------------------------------------


def test_week_bounds_is_the_previous_complete_monday_to_sunday():
    start, end = s._week_bounds(_dt.date(2026, 8, 18))  # a Tuesday
    assert (start.isoformat(), end.isoformat()) == ("2026-08-10", "2026-08-16")


def test_week_bounds_is_stable_across_the_reporting_week():
    # Monday standup, or catching up later in the week: same window either way.
    windows = {s._week_bounds(_dt.date(2026, 8, d)) for d in (17, 18, 19, 21, 23)}
    assert len(windows) == 1
    assert windows.pop()[0].isoformat() == "2026-08-10"


def test_week_bounds_on_sunday_still_reports_the_completed_week():
    start, end = s._week_bounds(_dt.date(2026, 8, 16))  # a Sunday
    assert (start.isoformat(), end.isoformat()) == ("2026-08-03", "2026-08-09")


def test_week_of_selects_the_week_containing_that_date():
    for day in (10, 12, 16):
        start, end = s._week_bounds(_dt.date(2026, 8, 18), week_of=_dt.date(2026, 8, day))
        assert (start.isoformat(), end.isoformat()) == ("2026-08-10", "2026-08-16")


def test_week_bounds_always_spans_seven_days():
    start, end = s._week_bounds(_dt.date(2026, 1, 1))
    assert (end - start).days == 6


# --- Weekly query construction ------------------------------------------


def _wq(mode, **kw):
    kw.setdefault("orgs", ("posit-dev", "rstudio"))
    kw.setdefault("repo", None)
    return s._weekly_query(mode, "jat255", kw["orgs"], _dt.date(2026, 8, 10), _dt.date(2026, 8, 16), kw["repo"])


def test_merged_query_uses_an_exact_merge_date_range():
    q = _wq("merged")
    assert "is:pr" in q and "is:merged" in q and "author:jat255" in q
    assert "merged:2026-08-10..2026-08-16" in q


def test_closed_issue_query_filters_on_close_date():
    q = _wq("closed-issue")
    assert "is:issue" in q and "is:closed" in q and "assignee:jat255" in q
    assert "closed:2026-08-10..2026-08-16" in q


def test_unmerged_query_excludes_merged_prs():
    q = _wq("unmerged")
    assert "is:unmerged" in q and "is:closed" in q
    assert "closed:2026-08-10..2026-08-16" in q


def test_reviewed_candidate_query_excludes_my_own_prs():
    # reviewed-by: also matches review-type comments on your own PRs.
    q = _wq("reviewed-candidates")
    assert "reviewed-by:jat255" in q
    assert "-author:jat255" in q


def test_reviewed_candidate_query_is_an_open_ended_superset():
    # Submitting a review bumps updated_at, so >= start cannot miss a review;
    # exact dates come from the reviews endpoint afterwards.
    q = _wq("reviewed-candidates")
    assert "updated:>=2026-08-10" in q
    assert "2026-08-16" not in q


def test_weekly_queries_respect_org_and_repo_scoping():
    assert "org:hyperspy" in _wq("merged", orgs=("hyperspy",))
    q = _wq("merged", repo="py-shiny")
    assert "repo:posit-dev/py-shiny" in q and "org:" not in q


def test_build_reviews_cmd_targets_the_pulls_endpoint():
    assert s._build_gh_reviews_cmd("posit-dev", "py-shiny", 2457) == [
        "gh",
        "api",
        "repos/posit-dev/py-shiny/pulls/2457/reviews",
    ]


# --- Review date resolution ---------------------------------------------


def _resolve(reviews, start=(2026, 8, 10), end=(2026, 8, 16)):
    return s._parse_reviews(json.dumps(reviews), "jat255", _dt.date(*start), _dt.date(*end))


def test_review_inside_the_window_resolves_to_its_date():
    assert _resolve([_review("jat255", "2026-08-12T09:00:00Z")]) == "2026-08-12T09:00:00Z"


def test_reviews_on_both_window_boundaries_are_included():
    assert _resolve([_review("jat255", "2026-08-10T00:00:01Z")])
    assert _resolve([_review("jat255", "2026-08-16T23:59:59Z")])


def test_review_after_the_window_is_excluded():
    # The live case that broke the naive query: reviewed Aug 18, reported for Aug 10-16.
    assert _resolve([_review("jat255", "2026-08-18T19:03:54Z")]) is None


def test_review_before_the_window_is_excluded():
    assert _resolve([_review("jat255", "2026-08-09T23:59:59Z")]) is None


def test_reviews_by_other_people_are_ignored():
    assert _resolve([_review("schloerke", "2026-08-12T09:00:00Z")]) is None


def test_latest_in_window_review_wins_when_there_are_several():
    assert _resolve(
        [_review("jat255", "2026-08-11T09:00:00Z"), _review("jat255", "2026-08-14T09:00:00Z")]
    ) == "2026-08-14T09:00:00Z"


def test_unreviewed_and_malformed_payloads_resolve_to_none():
    assert _resolve([]) is None
    assert s._parse_reviews("nonsense", "jat255", _dt.date(2026, 8, 10), _dt.date(2026, 8, 16)) is None


# --- Merged / closed metadata -------------------------------------------


def test_parse_search_results_captures_merge_and_close_timestamps():
    item = s._parse_search_results(_search_payload(_merged_item("posit-dev", "r", 1)), "merged")["items"][0]
    assert item["merged_at"] == "2026-08-12T17:48:42Z"
    assert item["closed_at"] == "2026-08-12T17:48:42Z"


def test_weekly_items_sort_chronologically_by_their_event_date():
    late = _merged_item("posit-dev", "r", 1, merged="2026-08-15T00:00:00Z")
    early = _merged_item("posit-dev", "r", 2, merged="2026-08-11T00:00:00Z")
    items = s._parse_search_results(_search_payload(late, early), "merged")["items"]
    assert [i["number"] for i in s._sort_by_event(items, "merged")] == [2, 1]


# --- Issues closed by a merged PR ---------------------------------------


_PR = {"org": "posit-dev", "repo": "shinylive", "number": 246}


def _closing_node(number, org="posit-dev", repo="shinylive", state="CLOSED", closed="2026-08-12T18:00:00Z"):
    return {
        "number": number,
        "title": "T",
        "url": f"https://github.com/{org}/{repo}/issues/{number}",
        "state": state,
        "createdAt": "2026-08-01T00:00:00Z",
        "updatedAt": "2026-08-12T18:00:00Z",
        "closedAt": closed,
        "author": {"login": "jat255"},
    }


def _closing_payload(*nodes):
    return json.dumps(
        {"data": {"repository": {"pullRequest": {"closingIssuesReferences": {"nodes": list(nodes)}}}}}
    )


def _closing(*nodes, pr=None, start=(2026, 8, 10)):
    return s._parse_closing_issues(_closing_payload(*nodes), pr or _PR, _dt.date(*start))


def test_closing_issues_cmd_sends_a_typed_graphql_number():
    cmd = s._build_gh_closing_issues_cmd("posit-dev", "shinylive", 246)
    assert cmd[:3] == ["gh", "api", "graphql"]
    assert "closingIssuesReferences" in cmd[4]
    assert cmd[5:] == ["-f", "owner=posit-dev", "-f", "name=shinylive", "-F", "number=246"]


def test_issue_closed_by_my_merge_becomes_a_closed_issue_item():
    items = _closing(_closing_node(242))
    assert len(items) == 1
    assert items[0]["url"] == "https://github.com/posit-dev/shinylive/issues/242"
    assert items[0]["org"] == "posit-dev"
    assert items[0]["closed_at"] == "2026-08-12T18:00:00Z"
    assert items[0]["via_pr"] == "#246"


def test_linked_issue_still_open_is_not_reported_as_closed():
    assert _closing(_closing_node(242, state="OPEN", closed=None)) == []


def test_issue_closed_before_the_merge_window_is_excluded():
    # Already closed by something else before the PR landed.
    assert _closing(_closing_node(242, closed="2026-08-03T12:00:00Z")) == []


def test_issue_closed_just_after_the_window_still_counts():
    # A Sunday-night merge closes its issue on Monday UTC; the merge is what
    # the report is about, so the close is not bounded above.
    assert len(_closing(_closing_node(242, closed="2026-08-17T00:04:00Z"))) == 1


def test_cross_repo_closure_names_the_pr_repo():
    items = _closing(_closing_node(99, org="posit-dev", repo="py-shiny"))
    assert items[0]["via_pr"] == "posit-dev/shinylive#246"


def test_malformed_graphql_response_yields_no_issues():
    assert s._parse_closing_issues("not json", _PR, _dt.date(2026, 8, 10)) == []
    assert s._parse_closing_issues(json.dumps({"data": {"repository": None}}), _PR, _dt.date(2026, 8, 10)) == []


def test_merge_keeps_the_search_record_and_adds_the_pr_annotation():
    assigned = s._parse_search_results(_search_payload(_closed_issue_item("posit-dev", "shinylive", 242)), "closed-issue")["items"]
    via = _closing(_closing_node(242))
    merged = s._merge_closed_issues(assigned, via)
    assert len(merged) == 1
    assert merged[0]["closed_at"] == assigned[0]["closed_at"]
    assert merged[0]["via_pr"] == "#246"


def test_merge_reports_an_unassigned_issue_my_pr_closed():
    merged = s._merge_closed_issues([], _closing(_closing_node(242)))
    assert [i["number"] for i in merged] == [242]


def test_two_prs_closing_the_same_issue_report_it_once():
    other = {"org": "posit-dev", "repo": "shinylive", "number": 250}
    merged = s._merge_closed_issues([], _closing(_closing_node(242)) + _closing(_closing_node(242), pr=other))
    assert len(merged) == 1
    assert merged[0]["via_pr"] == "#246"


# --- Weekly formatting --------------------------------------------------


def test_merged_entry_shows_an_absolute_merge_date():
    item = s._parse_search_results(_search_payload(_merged_item("posit-dev", "r", 1)), "merged")["items"][0]
    lines = s._format_item_lines(item, 1, "merged")
    assert len(lines) == 3
    assert lines[2] == "   Merged: 2026-08-12"


def test_closed_entries_show_an_absolute_close_date():
    issue = s._parse_search_results(_search_payload(_closed_issue_item("posit-dev", "r", 1)), "closed-issue")["items"][0]
    assert s._format_item_lines(issue, 1, "closed-issue")[2] == "   Closed: 2026-08-14"
    pr = s._parse_search_results(_search_payload(_merged_item("posit-dev", "r", 2, merged="2026-08-13T00:00:00Z")), "unmerged")["items"][0]
    assert s._format_item_lines(pr, 1, "unmerged")[2] == "   Closed: 2026-08-13"


def test_pr_closed_issue_entry_names_the_pr_that_closed_it():
    item = _closing(_closing_node(242))[0]
    assert s._format_item_lines(item, 1, "closed-issue")[2] == "   Closed: 2026-08-12 | via PR #246"


def test_reviewed_entry_shows_pr_author_and_review_date():
    item = s._parse_search_results(_search_payload(_search_item("posit-dev", "py-shiny", 2457, login="schloerke")), "reviewed")["items"][0]
    item["reviewed_at"] = "2026-08-14T09:00:00Z"
    lines = s._format_item_lines(item, 1, "reviewed")
    assert len(lines) == 3
    assert lines[2] == "   Author: Barret Schloerke | Reviewed: 2026-08-14"


def test_weekly_empty_sections_have_their_own_placeholders():
    for mode, text in (
        ("merged", "_Nothing merged this week._"),
        ("closed-issue", "_No issues closed this week._"),
        ("reviewed", "_No PRs reviewed this week._"),
        ("unmerged", "_Nothing closed unmerged this week._"),
    ):
        assert text in "\n".join(s._format_section_markdown([], "H", mode))


# --- Weekly dashboard assembly ------------------------------------------


def _weekly(**kw):
    base = {
        "week_start": _dt.date(2026, 8, 10),
        "week_end": _dt.date(2026, 8, 16),
        "merged": [],
        "closed_issues": [],
        "reviewed": [],
        "unmerged": [],
        "side_merged": [],
        "side_closed_issues": [],
        "side_reviewed": [],
        "side_unmerged": [],
        "truncated": [],
    }
    base.update(kw)
    return base


def test_weekly_report_headline_states_the_window():
    md = s.format_weekly_markdown(_weekly())
    assert md.startswith("# Weekly Standup Summary")
    assert "Week of 2026-08-10 to 2026-08-16" in md


def test_weekly_report_orders_merged_work_first():
    md = s.format_weekly_markdown(
        _weekly(merged=s._parse_search_results(_search_payload(_merged_item("posit-dev", "r", 1)), "merged")["items"])
    )
    assert md.index("## Merged PRs (1)") < md.index("## Issues Closed")
    assert md.index("## Issues Closed") < md.index("## PRs Reviewed")


def test_weekly_side_projects_are_nested_and_omitted_when_empty():
    assert "Side Projects" not in s.format_weekly_markdown(_weekly())
    md = s.format_weekly_markdown(
        _weekly(
            side_merged=s._parse_search_results(_search_payload(_merged_item("hyperspy", "exspy", 9)), "merged")["items"],
            side_label="hyperspy",
        )
    )
    assert "## Side Projects - hyperspy (1)" in md
    assert "### Merged PRs (1)" in md


def test_weekly_json_carries_the_window_and_sections():
    data = json.loads(
        s.format_weekly_json(
            _weekly(merged=s._parse_search_results(_search_payload(_merged_item("posit-dev", "r", 1)), "merged")["items"])
        )
    )
    assert data["week_start"] == "2026-08-10"
    assert data["week_end"] == "2026-08-16"
    assert data["sections"]["merged"]["total"] == 1


def test_weekly_has_data_ignores_the_window_metadata():
    assert not s._has_data(_weekly())
    assert s._has_data(_weekly(side_reviewed=[{"org": "hyperspy"}]))
