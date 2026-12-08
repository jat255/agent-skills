#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""
Standup Dashboard CLI.

Builds a morning dashboard from GitHub alone, across several orgs at once:

1. Unread activity you may not have seen (via the GitHub notifications API)
2. PRs awaiting your review
3. Issues assigned to or authored by you
4. Your authored PRs
5. With --side-projects, the same four again for side-project orgs

With --weekly it instead reports what landed during the previous complete
Monday-to-Sunday week: PRs merged, issues closed (both the ones assigned to you
and the ones your merged PRs closed), PRs reviewed, and PRs closed without
merging.

Every list is sorted oldest-first, on the principle that the thing which has sat
longest is the thing most at risk of being forgotten.

Usage:
    uv run standup.py [options]

Options:
    --weekly               Report last week's landed work instead of today's dashboard
    --week-of DATE         With --weekly, report the week containing YYYY-MM-DD
    --org ORG              Primary org to scan (repeatable; overrides the default list)
    --repo REPO            Filter to a repo, either "name" or "org/name"
    --include-drafts       Include draft PRs
    --all-notifications    Include unread activity from orgs outside the scanned set
    --skip-notifications   Skip the new-activity sections
    --skip-issues          Skip the issues section
    --skip-reviews         Skip the review-requested section
    --skip-authored        Skip the authored PRs section
    --side-projects        Add a section for side-project orgs (off by default)
    --format FORMAT        Output format: markdown (default) or json
    --limit N              Max items per query (default: 100, the API cap)

Exit Codes:
    0 - Success (at least one section has data)
    1 - General error
    2 - GitHub auth error
    3 - Rate limited
    4 - All sections empty
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone

_EXIT_AUTH = 2
_EXIT_RATE_LIMIT = 3
_EXIT_EMPTY = 4

_TITLE_MAX_LEN = 80

# Orgs whose work is the day job, and orgs that are side projects. Side-project
# orgs are only scanned when --side-projects asks for them, and even then their
# items are never interleaved with the primary ones; they get their own section.
_PRIMARY_ORGS = ("posit-dev", "rstudio")
_SIDE_ORGS = ("hyperspy",)

# github.com/<org>/<repo>/pull/<n> -> index 3 is the org, 4 is the repo.
_URL_ORG_INDEX = 3
_URL_REPO_INDEX = 4

# GitHub's search endpoint returns at most 100 items per page.
_SEARCH_PAGE_MAX = 100

# Notification subjects arrive as API URLs (.../pulls/169) while search results
# arrive as browser URLs (.../pull/169), so correlation goes through a parsed
# (org, repo, number) key rather than string equality on the URLs.
_SUBJECT_URL_RE = re.compile(r"/repos/([^/]+)/([^/]+)/(issues|pulls)/(\d+)")

# Only these notification subjects have an issue/PR number to correlate on.
# Release, Discussion, CheckSuite and friends are dropped.
_CORRELATABLE_SUBJECTS = ("Issue", "PullRequest")

_ISSUE_MODES = ("assigned-issue", "authored-issue")

# Weekly-report modes. These render an absolute event date rather than a
# relative age, because a fixed reporting window makes "12d" meaningless.
_WEEKLY_MODES = ("merged", "closed-issue", "unmerged", "reviewed")

# Which timestamp orders each weekly section.
_EVENT_FIELDS = {
    "merged": "merged_at",
    "closed-issue": "closed_at",
    "unmerged": "closed_at",
    "reviewed": "reviewed_at",
}

_EMPTY_MESSAGES = {
    "review": "_No PRs awaiting your review._",
    "author": "_No open authored PRs._",
    "issue": "_No open issues._",
    "notification": "_No unread activity._",
    "merged": "_Nothing merged this week._",
    "closed-issue": "_No issues closed this week._",
    "reviewed": "_No PRs reviewed this week._",
    "unmerged": "_Nothing closed unmerged this week._",
}

# GitHub login -> display name for shiny team members (fallback: login).
# Maintenance: update this dict when team membership changes.
_GH_USER_NAMES = {
    "jcheng5": "Joe Cheng",
    "jat255": "Joshua Taillon",
    "cpsievert": "Carson Sievert",
    "schloerke": "Barret Schloerke",
    "karangattu": "Karan Gathani",
    "gadenbuie": "Garrick Aden-Buie",
    "wch": "Winston Chang",
    "simonpcouch": "Simon Couch",
    "skaltman": "Sara Altman",
    "cscheid": "Carlos Scheidegger",
    "hadley": "Hadley Wickham",
    "shikokuchuo": "Charlie Gao",
    "waddella": "Adrian Waddell",
}


def _get_gh_user() -> str:
    """Get current GitHub username."""
    result = subprocess.run(
        ["gh", "api", "user", "--jq", ".login"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if result.returncode != 0:
        print(
            "Error: GitHub CLI not authenticated. Run 'gh auth login'.",
            file=sys.stderr,
        )
        sys.exit(_EXIT_AUTH)
    return result.stdout.strip()


# --- Query construction ---


def _repo_qualifiers(repo: str | None, orgs: tuple[str, ...]) -> list[str]:
    """Build `repo:` qualifiers for a repo filter.

    A bare repo name is ambiguous once more than one org is in play, so it is
    expanded across every scanned org. Orgs that have no such repo simply
    contribute no matches.
    """
    if not repo:
        return []
    if "/" in repo:
        return [f"repo:{repo}"]
    return [f"repo:{org}/{repo}" for org in orgs]


def _search_query(
    query_type: str,
    user: str,
    orgs: tuple[str, ...],
    repo: str | None = None,
    include_drafts: bool = False,
) -> str:
    """Build the `q=` value for one search/issues query.

    Repeated `org:` qualifiers are OR'd by GitHub, so a single query can span
    every scanned org and the results get partitioned by org afterwards.
    """
    is_issue = query_type in _ISSUE_MODES
    qualifiers = {
        "review": f"review-requested:{user}",
        "author": f"author:{user}",
        "assigned-issue": f"assignee:{user}",
        "authored-issue": f"author:{user}",
    }

    parts = ["is:issue" if is_issue else "is:pr", "is:open", qualifiers[query_type]]

    if not is_issue and not include_drafts:
        parts.append("draft:false")

    repo_quals = _repo_qualifiers(repo, orgs)
    if repo_quals:
        # A repo filter already pins the org, so org qualifiers would be noise.
        parts.extend(repo_quals)
    else:
        parts.extend(f"org:{org}" for org in orgs)

    return " ".join(parts)


def _page_size(limit: int) -> int:
    return min(max(limit, 1), _SEARCH_PAGE_MAX)


def _build_gh_search_cmd(
    query_type: str,
    user: str,
    orgs: tuple[str, ...],
    repo: str | None = None,
    include_drafts: bool = False,
    limit: int = _SEARCH_PAGE_MAX,
) -> list[str]:
    """Build a `gh api search/issues` command."""
    query = _search_query(query_type, user, orgs, repo, include_drafts)
    return [
        "gh",
        "api",
        "search/issues",
        # -X GET is required: with -f alone, gh sends a POST and the request fails.
        "-X",
        "GET",
        "-f",
        f"q={query}",
        "-f",
        f"per_page={_page_size(limit)}",
        "-f",
        "sort=created",
        "-f",
        "order=asc",
    ]


def _build_gh_notifications_cmd(limit: int = _SEARCH_PAGE_MAX) -> list[str]:
    """Build a `gh api notifications` command for unread notifications."""
    return [
        "gh",
        "api",
        "notifications",
        # Same -X GET requirement as above; without it this endpoint 404s.
        "-X",
        "GET",
        "-f",
        f"per_page={_page_size(limit)}",
    ]


def _week_bounds(today: date, week_of: date | None = None) -> tuple[date, date]:
    """Return the (Monday, Sunday) window to report on.

    Without --week-of this is the previous *complete* week, so a Monday standup
    and a Wednesday catch-up both report the same seven days.
    """
    if week_of is not None:
        start = week_of - timedelta(days=week_of.weekday())
    else:
        this_monday = today - timedelta(days=today.weekday())
        start = this_monday - timedelta(days=7)
    return start, start + timedelta(days=6)


def _weekly_query(
    query_type: str,
    user: str,
    orgs: tuple[str, ...],
    start: date,
    end: date,
    repo: str | None = None,
) -> str:
    """Build the `q=` value for one weekly-report query."""
    first, last = start.isoformat(), end.isoformat()
    specs = {
        "merged": ["is:pr", "is:merged", f"author:{user}", f"merged:{first}..{last}"],
        "closed-issue": ["is:issue", "is:closed", f"assignee:{user}", f"closed:{first}..{last}"],
        "unmerged": [
            "is:pr",
            "is:closed",
            "is:unmerged",
            f"author:{user}",
            f"closed:{first}..{last}",
        ],
        # `reviewed-by` also matches review-type comments on your own PRs, hence
        # the -author exclusion. There is no "reviewed on this date" qualifier,
        # but submitting a review bumps updated_at, so an open-ended `updated:>=`
        # is a superset that cannot miss a review; _parse_reviews then pins the
        # exact date. Filtering on `updated:first..last` instead would both miss
        # reviews on PRs touched after the window and admit PRs reviewed long ago.
        "reviewed-candidates": [
            "is:pr",
            f"reviewed-by:{user}",
            f"-author:{user}",
            f"updated:>={first}",
        ],
    }

    parts = list(specs[query_type])
    repo_quals = _repo_qualifiers(repo, orgs)
    parts.extend(repo_quals if repo_quals else [f"org:{org}" for org in orgs])
    return " ".join(parts)


def _build_gh_weekly_cmd(
    query_type: str,
    user: str,
    orgs: tuple[str, ...],
    start: date,
    end: date,
    repo: str | None = None,
    limit: int = _SEARCH_PAGE_MAX,
) -> list[str]:
    """Build a `gh api search/issues` command for one weekly-report query."""
    query = _weekly_query(query_type, user, orgs, start, end, repo)
    return [
        "gh",
        "api",
        "search/issues",
        "-X",
        "GET",
        "-f",
        f"q={query}",
        "-f",
        f"per_page={_page_size(limit)}",
        "-f",
        "sort=updated",
        "-f",
        "order=desc",
    ]


def _build_gh_reviews_cmd(org: str, repo: str, number: int) -> list[str]:
    """Build a command listing the reviews on one PR."""
    return ["gh", "api", f"repos/{org}/{repo}/pulls/{number}/reviews"]


# The issue-to-PR closing link is only exposed through GraphQL, so a merged PR's
# closures cannot come out of the same search that found the PR. 25 nodes is far
# past what one PR realistically closes.
_CLOSING_ISSUES_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      closingIssuesReferences(first: 25) {
        nodes {
          number
          title
          url
          state
          createdAt
          updatedAt
          closedAt
          author { login }
        }
      }
    }
  }
}
"""


def _build_gh_closing_issues_cmd(org: str, repo: str, number: int) -> list[str]:
    """Build a command listing the issues one PR closes."""
    return [
        "gh",
        "api",
        "graphql",
        "-f",
        f"query={_CLOSING_ISSUES_QUERY}",
        "-f",
        f"owner={org}",
        "-f",
        f"name={repo}",
        "-F",
        f"number={number}",
    ]


# --- Parsing ---


def _age_display(timestamp: str) -> str:
    """Format age from an ISO timestamp as a human-readable string."""
    try:
        created = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        delta = datetime.now(timezone.utc) - created
        days = delta.days
        if days >= 1:
            return f"{days}d"
        hours = delta.seconds // 3600
        if hours >= 1:
            return f"{hours}h"
        minutes = delta.seconds // 60
        return f"{max(minutes, 1)}m"
    except (ValueError, TypeError, AttributeError):
        return "?"


def _org_repo_from_html_url(html_url: str) -> tuple[str, str]:
    """Pull (org, repo) out of a github.com browser URL."""
    parts = html_url.split("/")
    org = parts[_URL_ORG_INDEX] if len(parts) > _URL_ORG_INDEX else ""
    repo = parts[_URL_REPO_INDEX] if len(parts) > _URL_REPO_INDEX else ""
    return org, repo


def _item_key(item: dict) -> tuple[str, str, int]:
    """Correlation key for a search result."""
    return (
        (item.get("org") or "").lower(),
        (item.get("repo") or "").lower(),
        int(item.get("number") or 0),
    )


def _notification_key(subject_url: str) -> tuple[str, str, int] | None:
    """Correlation key for a notification subject, or None if it has no number."""
    match = _SUBJECT_URL_RE.search(subject_url or "")
    if not match:
        return None
    org, repo, _kind, number = match.groups()
    return (org.lower(), repo.lower(), int(number))


def _item_record(
    *,
    title: str,
    url: str,
    number: int,
    login: str,
    created_at: str,
    updated_at: str,
    closed_at: str = "",
    merged_at: str = "",
) -> dict:
    """Build the item shape every section shares.

    Search results and GraphQL nodes name their fields differently, so both
    normalize through here; the formatters and the JSON output then only ever
    see one shape.
    """
    org, repo = _org_repo_from_html_url(url)
    return {
        "title": title,
        "url": url,
        "org": org,
        "repo": repo,
        "number": number,
        "author": _GH_USER_NAMES.get(login, login),
        "author_login": login,
        "created_at": created_at,
        "updated_at": updated_at,
        "closed_at": closed_at,
        "merged_at": merged_at,
        "age_display": _age_display(created_at),
        "updated_age_display": _age_display(updated_at),
        "new_activity": None,
    }


def _parse_search_results(raw: str, mode: str) -> dict:
    """Parse a search/issues response into a simplified item list."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {"mode": mode, "total_count": 0, "items": [], "truncated": False}

    total = data.get("total_count", 0)
    items = []

    for entry in data.get("items", []):
        item = _item_record(
            title=entry.get("title", ""),
            url=entry.get("html_url", ""),
            number=entry.get("number", 0),
            login=(entry.get("user") or {}).get("login", ""),
            created_at=entry.get("created_at", ""),
            updated_at=entry.get("updated_at", ""),
            closed_at=entry.get("closed_at") or "",
            merged_at=(entry.get("pull_request") or {}).get("merged_at") or "",
        )
        if mode == "assigned-issue":
            item["roles"] = ["Assigned"]
        elif mode == "authored-issue":
            item["roles"] = ["Authored"]

        items.append(item)

    return {
        "mode": mode,
        "total_count": total,
        "items": items,
        # total_count spans every scanned org, so it is only used to detect that
        # the page cap hid results, never to report a section's size.
        "truncated": total > len(items),
    }


def _parse_notifications(raw: str) -> list[dict]:
    """Parse unread notifications into correlatable issue/PR references."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(data, list):
        return []

    notifications = []
    for entry in data:
        subject = entry.get("subject") or {}
        subject_type = subject.get("type", "")
        if subject_type not in _CORRELATABLE_SUBJECTS:
            continue
        key = _notification_key(subject.get("url", ""))
        if key is None:
            continue

        org, repo, number = key
        full_name = (entry.get("repository") or {}).get("full_name", "")
        if "/" in full_name:
            org, repo = full_name.split("/", 1)
        path = "pull" if subject_type == "PullRequest" else "issues"
        updated_at = entry.get("updated_at", "")

        notifications.append(
            {
                "title": subject.get("title", ""),
                "url": f"https://github.com/{org}/{repo}/{path}/{number}",
                "org": org,
                "repo": repo,
                "number": number,
                "subject_type": subject_type,
                "reason": entry.get("reason", ""),
                "updated_at": updated_at,
                "updated_age_display": _age_display(updated_at),
                "key": key,
            }
        )

    notifications.sort(key=lambda n: n.get("updated_at") or "")
    return notifications


def _parse_reviews(raw: str, user: str, start: date, end: date) -> str | None:
    """Return the latest timestamp at which `user` reviewed, within the window.

    None means the user submitted no review inside the window, so the PR does
    not belong in this week's report.
    """
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, list):
        return None

    first, last = start.isoformat(), end.isoformat()
    submitted = [
        review.get("submitted_at", "")
        for review in data
        if (review.get("user") or {}).get("login", "").lower() == user.lower()
        and first <= review.get("submitted_at", "")[:10] <= last
    ]
    return max(submitted) if submitted else None


def _pr_reference(pr: dict, org: str, repo: str) -> str:
    """Render the PR that closed an issue, qualified only when it lives elsewhere."""
    number = pr.get("number", 0)
    same_repo = (pr.get("org") or "").lower() == (org or "").lower() and (
        pr.get("repo") or ""
    ).lower() == (repo or "").lower()
    return f"#{number}" if same_repo else f"{pr.get('org')}/{pr.get('repo')}#{number}"


def _parse_closing_issues(raw: str, pr: dict, start: date) -> list[dict]:
    """Turn one merged PR's closing references into closed-issue items.

    Only issues that really are closed count, and only those closed no earlier
    than the window start: an issue already closed before the merge was closed by
    something else. There is deliberately no upper bound, so a merge in the
    window's last minutes still counts the close it triggers just after midnight.
    """
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(data, dict):
        return []

    pull = ((data.get("data") or {}).get("repository") or {}).get("pullRequest") or {}
    nodes = (pull.get("closingIssuesReferences") or {}).get("nodes") or []

    issues = []
    for entry in nodes:
        if not isinstance(entry, dict):
            continue
        if (entry.get("state") or "").upper() != "CLOSED":
            continue
        closed_at = entry.get("closedAt") or ""
        if closed_at[:10] < start.isoformat():
            continue

        item = _item_record(
            title=entry.get("title", ""),
            url=entry.get("url", ""),
            number=entry.get("number", 0),
            login=(entry.get("author") or {}).get("login", ""),
            created_at=entry.get("createdAt", ""),
            updated_at=entry.get("updatedAt", ""),
            closed_at=closed_at,
        )
        item["via_pr"] = _pr_reference(pr, item["org"], item["repo"])
        issues.append(item)

    return issues


def _merge_closed_issues(assigned: list[dict], via_prs: list[dict]) -> list[dict]:
    """Union issues closed as your assignments with issues your merges closed.

    An issue can arrive from both directions, and two merged PRs can both claim
    the same issue. The search record is the richer one, so it wins on every
    field; the only thing a duplicate contributes is the `via_pr` annotation.
    """
    merged: dict[tuple[str, str, int], dict] = {}
    for item in list(assigned) + list(via_prs):
        key = _item_key(item)
        existing = merged.get(key)
        if existing is None:
            merged[key] = dict(item)
        elif item.get("via_pr") and not existing.get("via_pr"):
            existing["via_pr"] = item["via_pr"]
    return list(merged.values())


def _sort_by_event(items: list[dict], mode: str) -> list[dict]:
    """Order a weekly section chronologically by the event it reports."""
    field = _EVENT_FIELDS.get(mode, "created_at")
    return sorted(items, key=lambda item: item.get(field) or "")


# --- Grouping and correlation ---


def _partition(items: list[dict], orgs: tuple[str, ...]) -> list[dict]:
    """Keep only the items belonging to one org tier."""
    wanted = {org.lower() for org in orgs}
    return [item for item in items if (item.get("org") or "").lower() in wanted]


def _union_issues(assigned: list[dict], authored: list[dict]) -> list[dict]:
    """Merge assigned and authored issues, combining roles for overlaps.

    Search cannot OR `assignee:` with `author:` in one query, so the two result
    sets are fetched separately and unioned here.
    """
    merged: dict[tuple[str, str, int], dict] = {}
    for item in list(assigned) + list(authored):
        key = _item_key(item)
        if key in merged:
            for role in item.get("roles", []):
                if role not in merged[key]["roles"]:
                    merged[key]["roles"].append(role)
        else:
            merged[key] = dict(item, roles=list(item.get("roles", [])))

    issues = list(merged.values())
    issues.sort(key=lambda i: i.get("created_at") or "")
    return issues


def _annotate_new_activity(items: list[dict], notifications: list[dict]) -> set:
    """Mark items that have unread activity; return the keys that matched."""
    by_key = {n["key"]: n for n in notifications}
    matched = set()
    for item in items:
        key = _item_key(item)
        notification = by_key.get(key)
        if notification:
            item["new_activity"] = notification["reason"]
            matched.add(key)
    return matched


def _group_unmatched(
    notifications: list[dict],
    matched_keys: set,
    primary_orgs: tuple[str, ...],
    side_orgs: tuple[str, ...],
) -> dict[str, list[dict]]:
    """Split notifications that matched no dashboard item into org tiers."""
    primary = {org.lower() for org in primary_orgs}
    side = {org.lower() for org in side_orgs}
    groups: dict[str, list[dict]] = {"primary": [], "side": [], "other": []}

    for notification in notifications:
        if notification["key"] in matched_keys:
            continue
        org = (notification.get("org") or "").lower()
        if org in primary:
            groups["primary"].append(notification)
        elif org in side:
            groups["side"].append(notification)
        else:
            groups["other"].append(notification)

    return groups


# --- Formatting ---


def _truncate_title(title: str) -> str:
    """Truncate title to _TITLE_MAX_LEN with ellipsis."""
    if len(title) <= _TITLE_MAX_LEN:
        return title
    return title[: _TITLE_MAX_LEN - 3] + "..."


def _date_display(timestamp: str) -> str:
    """Render an ISO timestamp as a bare YYYY-MM-DD date."""
    return timestamp[:10] if timestamp and len(timestamp) >= 10 else "?"


def _role_label(roles: list[str]) -> str:
    """Render roles as "Assigned", "Authored" or "Assigned, authored"."""
    if not roles:
        return ""
    return ", ".join([roles[0]] + [role.lower() for role in roles[1:]])


def _format_item_lines(item: dict, index: int, mode: str) -> list[str]:
    """Render one entry as exactly three lines: URL, title, metadata."""
    lines = [
        f"{index}. {item.get('url', '')}",
        f"   {_truncate_title(item.get('title', ''))}",
    ]

    meta = []
    if item.get("new_activity"):
        meta.append(f"* new ({item['new_activity']})")

    if mode == "notification":
        meta.append(item.get("subject_type", ""))
        meta.append(f"Reason: {item.get('reason', '')}")
        meta.append(f"Updated: {item.get('updated_age_display', '')}")
    elif mode in _WEEKLY_MODES:
        if mode == "merged":
            merged = item.get("merged_at") or item.get("closed_at", "")
            meta.append(f"Merged: {_date_display(merged)}")
        elif mode == "reviewed":
            meta.append(f"Author: {item.get('author', '')}")
            meta.append(f"Reviewed: {_date_display(item.get('reviewed_at', ''))}")
        else:
            meta.append(f"Closed: {_date_display(item.get('closed_at', ''))}")
            if item.get("via_pr"):
                meta.append(f"via PR {item['via_pr']}")
    else:
        if mode == "review":
            meta.append(f"Author: {item.get('author', '')}")
        elif mode == "issue" and item.get("roles"):
            meta.append(_role_label(item["roles"]))
        meta.append(f"Age: {item.get('age_display', '')}")
        meta.append(f"Updated: {item.get('updated_age_display', '')}")

    lines.append("   " + " | ".join(meta))
    return lines


def _format_section_markdown(
    items: list[dict], header: str, mode: str, level: int = 2
) -> list[str]:
    """Render one section, counting the items actually listed."""
    lines = [f"{'#' * level} {header} ({len(items)})", ""]

    if not items:
        lines.extend([_EMPTY_MESSAGES.get(mode, "_Nothing to show._"), ""])
        return lines

    for index, item in enumerate(items, 1):
        lines.extend(_format_item_lines(item, index, mode))
        lines.extend(["", ""])

    return lines


_DAILY_SIDE_SECTIONS = (
    ("new_side", "New Activity", "notification"),
    ("side_review", "Awaiting Your Review", "review"),
    ("side_issues", "Issues", "issue"),
    ("side_authored", "Your Open PRs", "author"),
)
_NON_SECTION_KEYS = ("truncated", "side_label", "week_start", "week_end")

_WEEKLY_SECTIONS = (
    ("merged", "Merged PRs", "merged"),
    ("closed_issues", "Issues Closed", "closed-issue"),
    ("reviewed", "PRs Reviewed", "reviewed"),
    ("unmerged", "Closed Without Merging", "unmerged"),
)
_WEEKLY_SIDE_SECTIONS = tuple(("side_" + key, header, mode) for key, header, mode in _WEEKLY_SECTIONS)
_WEEKLY_SIDE_KEYS = tuple(key for key, _h, _m in _WEEKLY_SIDE_SECTIONS)


def _format_side_block(sections: dict, specs: tuple) -> list[str]:
    """Render the side-projects block, or nothing when it holds no items.

    Side-project work gets one collapsed block at the bottom so it never crowds
    out day-job work, no matter how much of it there is.
    """
    keys = [key for key, _header, _mode in specs]
    if not any(sections.get(key) for key in keys):
        return []

    side_label = sections.get("side_label") or ", ".join(_SIDE_ORGS)
    total = sum(len(sections.get(key) or []) for key in keys)
    lines = [f"## Side Projects - {side_label} ({total})", ""]
    for key, header, mode in specs:
        if sections.get(key):
            lines.extend(_format_section_markdown(sections[key], header, mode, level=3))
    return lines


def format_dashboard_markdown(sections: dict) -> str:
    """Combine all sections into a unified markdown dashboard.

    A section is omitted entirely when its value is None (skipped by flag) and
    rendered with a placeholder when it is an empty list.
    """
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = ["# Standup Dashboard", f"Generated: {timestamp}", ""]

    ordered = (
        ("new_primary", "New Activity", "notification"),
        ("review", "PRs Awaiting Your Review", "review"),
        ("issues", "Your Open Issues", "issue"),
        ("authored", "Your Open PRs", "author"),
    )
    for key, header, mode in ordered:
        if sections.get(key) is not None:
            lines.extend(_format_section_markdown(sections[key], header, mode))

    lines.extend(_format_side_block(sections, _DAILY_SIDE_SECTIONS))

    if sections.get("new_other") is not None:
        lines.extend(
            _format_section_markdown(
                sections["new_other"], "New Activity - Other Orgs", "notification"
            )
        )

    return "\n".join(lines)


def format_dashboard_json(sections: dict) -> str:
    """Combine all sections into a unified JSON output."""
    data: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "truncated": sections.get("truncated") or [],
        "sections": {},
    }

    for key, items in sections.items():
        if key in _NON_SECTION_KEYS or items is None:
            continue
        data["sections"][key] = {"total": len(items), "items": items}

    return json.dumps(data, indent=2, default=str)


def format_weekly_markdown(sections: dict) -> str:
    """Render the weekly landed-work report as markdown."""
    lines = [
        "# Weekly Standup Summary",
        f"Week of {sections['week_start'].isoformat()} to {sections['week_end'].isoformat()}",
        "",
    ]

    for key, header, mode in _WEEKLY_SECTIONS:
        if sections.get(key) is not None:
            lines.extend(_format_section_markdown(sections[key], header, mode))

    lines.extend(_format_side_block(sections, _WEEKLY_SIDE_SECTIONS))
    return "\n".join(lines)


def format_weekly_json(sections: dict) -> str:
    """Render the weekly landed-work report as JSON."""
    data: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "week_start": sections["week_start"].isoformat(),
        "week_end": sections["week_end"].isoformat(),
        "truncated": sections.get("truncated") or [],
        "sections": {},
    }

    for key, items in sections.items():
        if key in _NON_SECTION_KEYS or items is None:
            continue
        data["sections"][key] = {"total": len(items), "items": items}

    return json.dumps(data, indent=2, default=str)


def _has_data(sections: dict) -> bool:
    """True when any rendered section has at least one item."""
    return any(
        items
        for key, items in sections.items()
        if key not in _NON_SECTION_KEYS and items is not None
    )


# --- Fetching ---


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Morning standup dashboard",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    parser.add_argument(
        "--weekly",
        action="store_true",
        help="Report last week's landed work instead of today's dashboard",
    )
    parser.add_argument(
        "--week-of",
        metavar="DATE",
        help="With --weekly, report the week containing YYYY-MM-DD",
    )
    parser.add_argument(
        "--org",
        action="append",
        metavar="ORG",
        help="Primary org to scan (repeatable; overrides the default list)",
    )
    parser.add_argument("--repo", help='Filter to a repo, either "name" or "org/name"')
    parser.add_argument("--include-drafts", action="store_true", help="Include draft PRs")
    parser.add_argument(
        "--all-notifications",
        action="store_true",
        help="Include unread activity from orgs outside the scanned set",
    )
    parser.add_argument(
        "--skip-notifications", action="store_true", help="Skip the new-activity sections"
    )
    parser.add_argument("--skip-issues", action="store_true", help="Skip the issues section")
    parser.add_argument(
        "--skip-reviews", action="store_true", help="Skip review-requested PRs section"
    )
    parser.add_argument("--skip-authored", action="store_true", help="Skip authored PRs section")
    parser.add_argument(
        "--side-projects",
        action="store_true",
        help="Add a section for side-project orgs (off by default)",
    )
    parser.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Output format (default: markdown)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=_SEARCH_PAGE_MAX,
        help=f"Max items per query (default: {_SEARCH_PAGE_MAX}, the API cap)",
    )

    return parser.parse_args()


def _launch_procs(
    args, gh_user: str | None, search_orgs: tuple[str, ...]
) -> dict[str, subprocess.Popen]:
    """Launch every fetch as a parallel subprocess."""
    procs: dict[str, subprocess.Popen] = {}

    wanted = []
    if gh_user:
        if not args.skip_reviews:
            wanted.append(("review", "review"))
        if not args.skip_authored:
            wanted.append(("authored", "author"))
        if not args.skip_issues:
            wanted.append(("assigned_issues", "assigned-issue"))
            wanted.append(("authored_issues", "authored-issue"))

    for name, query_type in wanted:
        cmd = _build_gh_search_cmd(
            query_type,
            gh_user,
            search_orgs,
            repo=args.repo,
            include_drafts=args.include_drafts,
            limit=args.limit,
        )
        procs[name] = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )

    if not args.skip_notifications:
        procs["notifications"] = subprocess.Popen(
            _build_gh_notifications_cmd(args.limit),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    return procs


def _collect_proc(name: str, proc: subprocess.Popen) -> tuple[str, str, int]:
    """Wait for a subprocess and return (stdout, stderr, returncode)."""
    try:
        stdout, stderr = proc.communicate(timeout=30)
        return (stdout, stderr, proc.returncode)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        print(f"Warning: {name} fetch timed out", file=sys.stderr)
        return ("", "", 1)


def _exit_on_fatal_gh_error(stderr: str) -> None:
    """Auth and rate-limit failures affect every query, so they end the run."""
    if "401" in stderr or "auth" in stderr.lower():
        print("Error: GitHub CLI not authenticated. Run 'gh auth login'.", file=sys.stderr)
        sys.exit(_EXIT_AUTH)
    if "rate limit" in stderr.lower() or "403" in stderr:
        print("Error: GitHub API rate limit exceeded.", file=sys.stderr)
        sys.exit(_EXIT_RATE_LIMIT)


def _parse_search_proc(result: tuple[str, str, int], mode: str, label: str) -> dict:
    """Parse one search subprocess result, handling errors."""
    stdout, stderr, returncode = result
    if returncode != 0:
        _exit_on_fatal_gh_error(stderr)
        print(f"Warning: Failed to fetch {label}: {stderr.strip()}", file=sys.stderr)
        return {"mode": mode, "total_count": 0, "items": [], "truncated": False}
    return _parse_search_results(stdout, mode)


def _parse_notifications_proc(result: tuple[str, str, int]) -> list[dict]:
    """Parse the notifications subprocess result.

    A notifications failure degrades the dashboard rather than ending the run,
    since the rest of the sections are still useful without it.
    """
    stdout, stderr, returncode = result
    if returncode != 0:
        if "404" in stderr or "scope" in stderr.lower():
            print(
                "Warning: could not read notifications; the gh token needs the "
                "'repo' or 'notifications' scope.",
                file=sys.stderr,
            )
        else:
            print(f"Warning: Failed to fetch notifications: {stderr.strip()}", file=sys.stderr)
        return []
    return _parse_notifications(stdout)


_WEEKLY_QUERIES = {
    "merged": ("merged", "merged PRs"),
    "closed_issues": ("closed-issue", "closed issues"),
    "reviewed": ("reviewed-candidates", "reviewed PRs"),
    "unmerged": ("unmerged", "closed unmerged PRs"),
}


def _parse_week_of(value: str | None) -> date | None:
    """Parse the --week-of argument, or None when it was not given."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        print(f"Error: --week-of expects YYYY-MM-DD, got {value!r}.", file=sys.stderr)
        sys.exit(1)


def _resolve_reviews(candidates: list[dict], user: str, start: date, end: date) -> list[dict]:
    """Keep only the candidate PRs the user actually reviewed inside the window.

    Search can narrow to PRs the user has ever reviewed, but not to when. Each
    candidate's reviews are fetched to pin the real date; these run in parallel
    because the candidate list is normally small.
    """
    procs = {}
    for candidate in candidates:
        procs[_item_key(candidate)] = subprocess.Popen(
            _build_gh_reviews_cmd(candidate["org"], candidate["repo"], candidate["number"]),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    reviewed = []
    for candidate in candidates:
        label = f"reviews for {candidate['org']}/{candidate['repo']}#{candidate['number']}"
        stdout, stderr, returncode = _collect_proc(label, procs[_item_key(candidate)])
        if returncode != 0:
            print(f"Warning: could not read {label}: {stderr.strip()}", file=sys.stderr)
            continue
        reviewed_at = _parse_reviews(stdout, user, start, end)
        if reviewed_at:
            reviewed.append(dict(candidate, reviewed_at=reviewed_at))

    return reviewed


def _resolve_closing_issues(merged_prs: list[dict], start: date) -> list[dict]:
    """Collect the issues that this week's merged PRs closed.

    A PR that says "Fixes #123" closes the issue without touching its assignee,
    so the assignee search alone reports the merge but not the closure. The link
    costs one GraphQL query per merged PR; they run in parallel because a week's
    merge list is normally short.
    """
    procs = {}
    for pr in merged_prs:
        procs[_item_key(pr)] = subprocess.Popen(
            _build_gh_closing_issues_cmd(pr["org"], pr["repo"], pr["number"]),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    issues: list[dict] = []
    for pr in merged_prs:
        label = f"closing issues for {pr['org']}/{pr['repo']}#{pr['number']}"
        stdout, stderr, returncode = _collect_proc(label, procs[_item_key(pr)])
        if returncode != 0:
            print(f"Warning: could not read {label}: {stderr.strip()}", file=sys.stderr)
            continue
        issues.extend(_parse_closing_issues(stdout, pr, start))

    return issues


def _run_weekly(
    args,
    gh_user: str,
    primary_orgs: tuple[str, ...],
    side_orgs: tuple[str, ...],
    search_orgs: tuple[str, ...],
) -> dict:
    """Fetch and assemble the weekly landed-work report."""
    start, end = _week_bounds(datetime.now(timezone.utc).date(), _parse_week_of(args.week_of))

    wanted = dict(_WEEKLY_QUERIES)
    if args.skip_issues:
        wanted.pop("closed_issues")
    if args.skip_reviews:
        wanted.pop("reviewed")

    procs = {
        name: subprocess.Popen(
            _build_gh_weekly_cmd(
                query_type,
                gh_user,
                search_orgs,
                start,
                end,
                repo=args.repo,
                limit=args.limit,
            ),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for name, (query_type, _label) in wanted.items()
    }
    results = {name: _collect_proc(name, proc) for name, proc in procs.items()}
    parsed = {name: _parse_search_proc(results[name], *wanted[name]) for name in wanted}

    truncated = [name for name, data in parsed.items() if data["truncated"]]
    for name in truncated:
        print(
            f"Warning: {name} hit the {_SEARCH_PAGE_MAX}-item API cap; "
            "some results are not shown.",
            file=sys.stderr,
        )

    items = {
        name: (
            _resolve_reviews(parsed[name]["items"], gh_user, start, end)
            if name == "reviewed"
            else parsed[name]["items"]
        )
        for name in wanted
    }
    if "closed_issues" in wanted:
        items["closed_issues"] = _merge_closed_issues(
            items["closed_issues"], _resolve_closing_issues(items["merged"], start)
        )

    sections: dict = {
        "week_start": start,
        "week_end": end,
        "truncated": truncated,
        "side_label": ", ".join(side_orgs),
    }
    for key, _header, mode in _WEEKLY_SECTIONS:
        if key in wanted:
            sections[key] = _sort_by_event(_partition(items[key], primary_orgs), mode)
        else:
            sections[key] = None
        # None rather than [] when side projects are off, so the block is omitted
        # from JSON output entirely instead of reporting an empty section.
        sections[f"side_{key}"] = (
            _sort_by_event(_partition(items[key], side_orgs), mode)
            if side_orgs and key in wanted
            else None
        )

    return sections


def main():
    """Run the standup dashboard."""
    args = parse_args()

    primary_orgs = tuple(args.org) if args.org else _PRIMARY_ORGS
    side_orgs = _SIDE_ORGS if args.side_projects else ()
    search_orgs = primary_orgs + side_orgs

    if args.week_of and not args.weekly:
        print("Error: --week-of requires --weekly.", file=sys.stderr)
        sys.exit(1)

    if args.weekly:
        sections = _run_weekly(args, _get_gh_user(), primary_orgs, side_orgs, search_orgs)
        if args.format == "json":
            print(format_weekly_json(sections))
        else:
            print(format_weekly_markdown(sections))
        sys.exit(0 if _has_data(sections) else _EXIT_EMPTY)

    needs_search = not (args.skip_reviews and args.skip_authored and args.skip_issues)
    gh_user = _get_gh_user() if needs_search else None

    procs = _launch_procs(args, gh_user, search_orgs)
    results = {name: _collect_proc(name, proc) for name, proc in procs.items()}

    labels = {
        "review": ("review", "review PRs"),
        "authored": ("author", "authored PRs"),
        "assigned_issues": ("assigned-issue", "assigned issues"),
        "authored_issues": ("authored-issue", "authored issues"),
    }
    parsed = {
        name: _parse_search_proc(results[name], *labels[name])
        for name in labels
        if name in results
    }

    truncated = [name for name, data in parsed.items() if data["truncated"]]
    for name in truncated:
        print(
            f"Warning: {name} hit the {_SEARCH_PAGE_MAX}-item API cap; "
            "some results are not shown.",
            file=sys.stderr,
        )

    def items(name: str) -> list[dict]:
        return parsed[name]["items"] if name in parsed else []

    all_issues = (
        _union_issues(items("assigned_issues"), items("authored_issues"))
        if not args.skip_issues
        else []
    )

    sections: dict = {"truncated": truncated, "side_label": ", ".join(side_orgs)}
    sections["review"] = None if args.skip_reviews else _partition(items("review"), primary_orgs)
    sections["issues"] = None if args.skip_issues else _partition(all_issues, primary_orgs)
    sections["authored"] = (
        None if args.skip_authored else _partition(items("authored"), primary_orgs)
    )
    # None rather than [] when side projects are off, so the block is omitted
    # from JSON output entirely instead of reporting three empty sections.
    sections["side_review"] = _partition(items("review"), side_orgs) if side_orgs else None
    sections["side_issues"] = _partition(all_issues, side_orgs) if side_orgs else None
    sections["side_authored"] = _partition(items("authored"), side_orgs) if side_orgs else None

    if args.skip_notifications:
        sections["new_primary"] = None
        sections["new_side"] = None
        sections["new_other"] = None
    else:
        notifications = _parse_notifications_proc(results["notifications"])
        if not args.all_notifications:
            notifications = _partition(notifications, search_orgs)

        every_item = [
            item
            for key in ("review", "issues", "authored", "side_review", "side_issues", "side_authored")
            for item in (sections[key] or [])
        ]
        matched = _annotate_new_activity(every_item, notifications)
        groups = _group_unmatched(notifications, matched, primary_orgs, side_orgs)

        sections["new_primary"] = groups["primary"]
        sections["new_side"] = groups["side"] if side_orgs else None
        sections["new_other"] = groups["other"] if args.all_notifications else None

    if args.format == "json":
        print(format_dashboard_json(sections))
    else:
        print(format_dashboard_markdown(sections))

    sys.exit(0 if _has_data(sections) else _EXIT_EMPTY)


if __name__ == "__main__":
    main()
