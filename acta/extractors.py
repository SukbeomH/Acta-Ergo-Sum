"""GitHub 데이터 추출 함수들 — GitHubClient를 주입받는다."""

from __future__ import annotations

import base64
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import typer

from acta.client import GitHubClient, GitHubAPIError
from acta.collection_export import repository_visibility
from acta.writers import write_md
from acta.storage import merge_records

# ---------------------------------------------------------------------------
# GraphQL Queries
# ---------------------------------------------------------------------------

_REPO_QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    repositories(
      first: 100
      after: $after
      orderBy: {field: UPDATED_AT, direction: DESC}
      ownerAffiliations: [OWNER]
    ) {
      pageInfo { hasNextPage endCursor }
      nodes {
        id
        name
        nameWithOwner
        description
        url
        createdAt
        updatedAt
        pushedAt
        primaryLanguage { name }
        repositoryTopics(first: 20) { nodes { topic { name } } }
        isFork
        isPrivate visibility
        stargazerCount
        forkCount
        defaultBranchRef { name }
      }
    }
  }
}
"""

_COMMIT_QUERY = """
query($owner: String!, $name: String!, $since: GitTimestamp!, $after: String) {
  repository(owner: $owner, name: $name) {
    id
    nameWithOwner
    isPrivate visibility
    url
    defaultBranchRef {
      target {
        ... on Commit {
          history(first: 100, after: $after, since: $since) {
            pageInfo { hasNextPage endCursor }
            nodes {
              oid
              message
              committedDate
              additions
              deletions
              author { name email user { login } }
            }
          }
        }
      }
    }
  }
}
"""

_PR_QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    pullRequests(
      first: 50
      after: $after
      orderBy: {field: UPDATED_AT, direction: DESC}
    ) {
      pageInfo { hasNextPage endCursor }
      nodes {
        id
        number
        title
        state
        createdAt
        updatedAt
        mergedAt
        closedAt
        url
        body
        repository { id nameWithOwner isPrivate visibility }
        reviews(first: 20) {
          nodes {
            state
            body
            createdAt
            author { login }
          }
        }
        comments(first: 10) {
          nodes {
            body
            createdAt
            author { login }
          }
        }
      }
    }
  }
}
"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def repository_name(repo: dict, login: str) -> str:
    """Preserve the owner supplied by GitHub; support earlier cached responses."""
    if repo.get("nameWithOwner"):
        return repo["nameWithOwner"]
    url = repo.get("url", "")
    if url.startswith("https://github.com/"):
        return url.removeprefix("https://github.com/").strip("/")
    return f"{login}/{repo['name']}"


def _repository_filename(repo: dict, login: str) -> str:
    return repository_name(repo, login).replace("/", "__")


def _write_repository_md(
    directory: Path, repo: dict, login: str, frontmatter: dict, body: str, suffix: str = "",
) -> None:
    path = directory / f"{_repository_filename(repo, login)}{suffix}.md"
    write_md(path, frontmatter, body)
    legacy = directory / f"{repo['name']}{suffix}.md"
    if legacy != path and legacy.exists() and repo.get("url"):
        header = legacy.read_text(encoding="utf-8").split("---", 2)
        if len(header) == 3 and f"url: {repo['url']}" in header[1].splitlines():
            legacy.unlink()


def _iso_to_dt(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _fetch_language_breakdown(client: GitHubClient, owner: str, repo_name: str) -> list[str]:
    """REST API로 레포의 언어 비율을 가져온다. 퍼센트 문자열 리스트 반환."""
    data = client.rest(f"/repos/{owner}/{repo_name}/languages")
    if not isinstance(data, dict):
        raise GitHubAPIError("Invalid repository languages response")
    if not data:
        return []
    total = sum(data.values())
    if total == 0:
        return []
    return [f"{lang}: {bytes_val / total * 100:.1f}%" for lang, bytes_val in
            sorted(data.items(), key=lambda x: -x[1])]


# ---------------------------------------------------------------------------
# 1. Repositories
# ---------------------------------------------------------------------------


def extract_repositories(
    client: GitHubClient, base: Path, login: str, since: datetime
) -> list[dict]:
    typer.echo("→  Extracting repositories…")
    cursor: Optional[str] = None
    repos: list[dict] = []
    page = 0

    while True:
        variables: dict[str, Any] = {"login": login}
        if cursor:
            variables["after"] = cursor

        data = client.graphql(_REPO_QUERY, variables)
        if not data:
            raise GitHubAPIError("Missing GraphQL collection response")

        page_data = data["user"]["repositories"]
        nodes = page_data["nodes"]
        repos.extend(nodes)
        page += 1
        typer.echo(f"   page {page}: {len(nodes)} repos")

        if not page_data["pageInfo"]["hasNextPage"]:
            break
        cursor = page_data["pageInfo"]["endCursor"]
        time.sleep(client.rate_limit_delay)

    written = 0
    for repo in repos:
        topics = [n["topic"]["name"] for n in repo.get("repositoryTopics", {}).get("nodes", [])]
        lang = repo.get("primaryLanguage") or {}
        branch = repo.get("defaultBranchRef") or {}
        languages = _fetch_language_breakdown(client, *repository_name(repo, login).split("/", 1))

        frontmatter: dict[str, Any] = {
            "name": repo["name"],
            "name_with_owner": repository_name(repo, login),
            "url": repo["url"],
            "created_at": repo["createdAt"],
            "updated_at": repo["updatedAt"],
            "pushed_at": repo.get("pushedAt", ""),
            "language": lang.get("name", ""),
            "languages": languages,
            "topics": topics,
            "is_fork": repo["isFork"],
            "is_private": repository_visibility(repo) != "public",
            "stars": repo["stargazerCount"],
            "forks": repo["forkCount"],
            "default_branch": branch.get("name", "main"),
        }
        desc = repo.get("description") or ""
        body_lines = [f"## {repository_name(repo, login)}"]
        if desc:
            body_lines.append(f"\n> {desc}")
        body_lines.append("")
        body_lines.append(f"- **Language**: {lang.get('name', 'N/A')}")
        if languages:
            body_lines.append(f"- **Breakdown**: {', '.join(languages[:5])}")
        body_lines.append(f"- **Stars**: {repo['stargazerCount']} | **Forks**: {repo['forkCount']}")
        body_lines.append(f"- **Last push**: {repo.get('pushedAt', 'N/A')[:10]}")
        if topics:
            body_lines.append(f"- **Topics**: {', '.join(topics)}")
        _write_repository_md(base / "repositories", repo, login, frontmatter, "\n".join(body_lines))
        written += 1
        time.sleep(client.rate_limit_delay)

    typer.echo(f"✓  Repositories: {written} files written")
    return repos


# ---------------------------------------------------------------------------
# 1b. Contributed Repositories
# ---------------------------------------------------------------------------

_CONTRIBUTED_REPO_QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    repositories(
      first: 100
      after: $after
      orderBy: {field: UPDATED_AT, direction: DESC}
      ownerAffiliations: [COLLABORATOR, ORGANIZATION_MEMBER]
    ) {
      pageInfo { hasNextPage endCursor }
      nodes {
        id
        name
        nameWithOwner
        description
        url
        createdAt
        updatedAt
        pushedAt
        primaryLanguage { name }
        repositoryTopics(first: 20) { nodes { topic { name } } }
        isFork
        isPrivate visibility
        stargazerCount
        forkCount
        defaultBranchRef { name }
      }
    }
  }
}
"""


def extract_contributed_repos(
    client: GitHubClient, base: Path, login: str, since: datetime,
    exclude_names: set[str] | None = None,
) -> list[dict]:
    """Collect collaborator/org repositories, excluding full owner/name identities."""
    typer.echo("→  Extracting contributed repositories…")
    exclude = exclude_names or set()
    cursor: Optional[str] = None
    repos: list[dict] = []
    page = 0

    while True:
        variables: dict[str, Any] = {"login": login}
        if cursor:
            variables["after"] = cursor

        data = client.graphql(_CONTRIBUTED_REPO_QUERY, variables)
        if not data:
            raise GitHubAPIError("Missing GraphQL collection response")

        page_data = data["user"]["repositories"]
        nodes = page_data["nodes"]
        for node in nodes:
            if repository_name(node, login) not in exclude:
                repos.append(node)
        page += 1
        typer.echo(f"   page {page}: {len(nodes)} repos ({len(repos)} after dedup)")

        if not page_data["pageInfo"]["hasNextPage"]:
            break
        cursor = page_data["pageInfo"]["endCursor"]
        time.sleep(client.rate_limit_delay)

    written = 0
    for repo in repos:
        topics = [n["topic"]["name"] for n in repo.get("repositoryTopics", {}).get("nodes", [])]
        lang = repo.get("primaryLanguage") or {}
        branch = repo.get("defaultBranchRef") or {}
        languages = _fetch_language_breakdown(client, *repository_name(repo, login).split("/", 1))

        frontmatter: dict[str, Any] = {
            "name": repo["name"],
            "name_with_owner": repository_name(repo, login),
            "url": repo["url"],
            "created_at": repo["createdAt"],
            "updated_at": repo["updatedAt"],
            "pushed_at": repo.get("pushedAt", ""),
            "language": lang.get("name", ""),
            "languages": languages,
            "topics": topics,
            "is_fork": repo["isFork"],
            "is_private": repository_visibility(repo) != "public",
            "stars": repo["stargazerCount"],
            "forks": repo["forkCount"],
            "default_branch": branch.get("name", "main"),
            "contributed": True,
        }
        desc = repo.get("description") or ""
        body_lines = [f"## {repository_name(repo, login)}"]
        if desc:
            body_lines.append(f"\n> {desc}")
        body_lines.append("")
        body_lines.append(f"- **Language**: {lang.get('name', 'N/A')}")
        if languages:
            body_lines.append(f"- **Breakdown**: {', '.join(languages[:5])}")
        body_lines.append(f"- **Stars**: {repo['stargazerCount']} | **Forks**: {repo['forkCount']}")
        body_lines.append(f"- **Last push**: {repo.get('pushedAt', 'N/A')[:10]}")
        if topics:
            body_lines.append(f"- **Topics**: {', '.join(topics)}")
        body_lines.append(f"- **Contributed**: Yes")
        _write_repository_md(base / "repositories", repo, login, frontmatter, "\n".join(body_lines))
        written += 1
        time.sleep(client.rate_limit_delay)

    typer.echo(f"✓  Contributed Repositories: {written} files written")
    return repos


# ---------------------------------------------------------------------------
# 2. Commits
# ---------------------------------------------------------------------------


def extract_commits(
    client: GitHubClient, base: Path, login: str, repos: list[dict], since: datetime
) -> list[dict]:
    typer.echo("→  Extracting commits…")
    since_iso = since.strftime("%Y-%m-%dT%H:%M:%SZ")

    by_month: dict[str, list[dict]] = defaultdict(list)
    all_commits: list[dict] = []

    for repo in repos:
        repo_name = repo["name"]
        if repo.get("isFork"):
            continue

        cursor: Optional[str] = None
        seen_cursors = set()
        while True:
            variables: dict[str, Any] = {
                "owner": repository_name(repo, login).split("/", 1)[0],
                "name": repo_name,
                "since": since_iso,
            }
            if cursor:
                variables["after"] = cursor

            data = client.graphql(_COMMIT_QUERY, variables)
            if not data:
                raise GitHubAPIError("Missing commit history response")

            if not isinstance(data.get("repository"), dict):
                raise GitHubAPIError("Repository unavailable during commit collection")
            default_ref = data["repository"].get("defaultBranchRef")
            if not default_ref:
                break
            history = default_ref["target"]["history"]
            nodes = history["nodes"]

            for node in nodes:
                author = node.get("author") or {}
                user = author.get("user") or {}
                if user.get("login", "").lower() != login.lower():
                    continue
                entry = {
                    "repo": repository_name(repo, login),
                    "oid": node["oid"],
                    "sha": node["oid"][:7],
                    "message": node["message"].split("\n")[0],
                    "date": node["committedDate"],
                    "additions": node.get("additions", 0),
                    "deletions": node.get("deletions", 0),
                }
                all_commits.append(entry)

            if not history["pageInfo"]["hasNextPage"]:
                break
            cursor = history["pageInfo"]["endCursor"]
            if not cursor or cursor in seen_cursors:
                raise GitHubAPIError("Commit pagination did not advance")
            seen_cursors.add(cursor)
            time.sleep(client.rate_limit_delay)

        time.sleep(client.rate_limit_delay)

    all_commits = merge_records(base, "commits", all_commits, lambda row: (row["repo"], row["oid"]))
    for entry in all_commits:
        by_month[entry["date"][:7]].append(entry)

    for month, entries in sorted(by_month.items()):
        frontmatter: dict[str, Any] = {
            "period": month,
            "category": "commits",
            "total": len(entries),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        total_add = sum(e.get("additions", 0) for e in entries)
        total_del = sum(e.get("deletions", 0) for e in entries)
        lines = [f"## Commits — {month}", ""]
        lines.append(f"**Total: +{total_add} / -{total_del}**")
        lines.append("")
        for e in sorted(entries, key=lambda x: x["date"]):
            diff = f" (+{e.get('additions', 0)}/-{e.get('deletions', 0)})"
            lines.append(f"- `{e['date'][:10]}` **{e['repo']}** `{e['sha']}` {e['message']}{diff}")
        write_md(base / "commits" / f"{month}.md", frontmatter, "\n".join(lines))

    typer.echo(f"✓  Commits: {len(all_commits)} commits across {len(by_month)} months")
    return all_commits


# ---------------------------------------------------------------------------
# 3. Pull Requests & Reviews
# ---------------------------------------------------------------------------


def extract_pull_requests(
    client: GitHubClient, base: Path, login: str, since: datetime
) -> list[dict]:
    typer.echo("→  Extracting pull requests…")
    cursor: Optional[str] = None
    prs: list[dict] = []
    page = 0

    while True:
        variables: dict[str, Any] = {"login": login}
        if cursor:
            variables["after"] = cursor

        data = client.graphql(_PR_QUERY, variables)
        if not data:
            raise GitHubAPIError("Missing GraphQL collection response")

        page_data = data["user"]["pullRequests"]
        nodes = page_data["nodes"]

        reached_cutoff = False
        for node in nodes:
            updated = _iso_to_dt(node.get("updatedAt", node["createdAt"]))
            if updated < since:
                reached_cutoff = True
                break
            prs.append(node)

        page += 1
        typer.echo(f"   page {page}: {len(prs)} PRs so far")

        if reached_cutoff or not page_data["pageInfo"]["hasNextPage"]:
            break
        cursor = page_data["pageInfo"]["endCursor"]
        time.sleep(client.rate_limit_delay)

    prs = merge_records(base, "pull_requests", prs, lambda row: (row["repository"]["nameWithOwner"], row["number"]))

    for pr in prs:
        repo_name = pr["repository"]["nameWithOwner"].replace("/", "_")
        state = pr["state"]
        merged = "true" if pr.get("mergedAt") else "false"

        frontmatter: dict[str, Any] = {
            "pr_number": pr["number"],
            "title": pr["title"],
            "repository": pr["repository"]["nameWithOwner"],
            "state": state,
            "merged": merged,
            "created_at": pr["createdAt"],
            "merged_at": pr.get("mergedAt", ""),
            "closed_at": pr.get("closedAt", ""),
            "url": pr["url"],
            "category": "pull_request",
        }

        body_lines = [
            f"## PR #{pr['number']}: {pr['title']}",
            "",
            f"**Repository:** {pr['repository']['nameWithOwner']}  ",
            f"**State:** {state}  ",
            f"**Created:** {pr['createdAt'][:10]}",
        ]
        if pr.get("mergedAt"):
            body_lines.append(f"**Merged:** {pr['mergedAt'][:10]}")

        if pr.get("body", "").strip():
            body_lines += ["", "### Description", "", pr["body"].strip()]

        reviews = pr.get("reviews", {}).get("nodes", [])
        if reviews:
            body_lines += ["", "### Reviews"]
            for rev in reviews:
                author = (rev.get("author") or {}).get("login", "unknown")
                body_lines.append(
                    f"- **{author}** ({rev['state']}) on {rev['createdAt'][:10]}"
                )
                if rev.get("body", "").strip():
                    body_lines.append(f"  > {rev['body'].strip()[:200]}")

        filename = f"{repo_name}_pr{pr['number']}.md"
        write_md(
            base / "pull_requests" / filename,
            frontmatter,
            "\n".join(body_lines),
        )

    typer.echo(f"✓  Pull Requests: {len(prs)} files written")
    return prs


# ---------------------------------------------------------------------------
# 4. READMEs
# ---------------------------------------------------------------------------


def extract_readmes(
    client: GitHubClient, base: Path, login: str, repos: list[dict]
) -> int:
    typer.echo("→  Archiving READMEs…")
    written = 0

    for repo in repos:
        data = client.rest(f"/repos/{repository_name(repo, login)}/readme", allow_missing=True)

        if data is None:
            time.sleep(client.rate_limit_delay)
            continue

        if isinstance(data, dict) and "content" in data:
            content = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
        else:
            content = ""

        if not content.strip():
            time.sleep(client.rate_limit_delay)
            continue

        frontmatter: dict[str, Any] = {
            "repo": repository_name(repo, login),
            "url": repo.get("url", ""),
            "archived_at": datetime.now(timezone.utc).isoformat(),
            "category": "readme",
        }
        _write_repository_md(base / "readmes", repo, login, frontmatter, content, suffix="_readme")
        written += 1
        time.sleep(client.rate_limit_delay)

    typer.echo(f"✓  READMEs: {written} files archived")
    return written


# ---------------------------------------------------------------------------
# 5. Stars (GraphQL)
# ---------------------------------------------------------------------------

_STARS_QUERY = """
query($after: String) {
  viewer {
    starredRepositories(first: 100, after: $after, orderBy: {field: STARRED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      edges {
        starredAt
        node {
          nameWithOwner
          description
          url
          primaryLanguage { name }
          stargazerCount
          repositoryTopics(first: 10) { nodes { topic { name } } }
        }
      }
    }
  }
}
"""


def extract_stars(
    client: GitHubClient, base: Path, login: str, since: datetime,
) -> list[dict]:
    """GraphQL viewer.starredRepositories로 starred repos를 수집한다."""
    typer.echo("→  Extracting starred repositories…")

    by_month: dict[str, list[dict]] = defaultdict(list)
    all_stars: list[dict] = []
    cursor: Optional[str] = None

    while True:
        variables: dict[str, Any] = {}
        if cursor:
            variables["after"] = cursor

        data = client.graphql(_STARS_QUERY, variables)
        if not data:
            raise GitHubAPIError("Missing GraphQL collection response")

        starred = data["viewer"]["starredRepositories"]
        edges = starred["edges"]

        reached_cutoff = False
        for edge in edges:
            starred_at_str = edge["starredAt"]
            starred_at = _iso_to_dt(starred_at_str)

            if starred_at < since:
                reached_cutoff = True
                break

            node = edge["node"]
            lang = (node.get("primaryLanguage") or {}).get("name", "")
            topics = [t["topic"]["name"] for t in (node.get("repositoryTopics") or {}).get("nodes", [])]

            entry = {
                "starred_at": starred_at_str,
                "name": node.get("nameWithOwner", ""),
                "description": (node.get("description") or "").strip(),
                "url": node.get("url", ""),
                "language": lang,
                "topics": topics,
                "stars": node.get("stargazerCount", 0),
            }
            all_stars.append(entry)

        if reached_cutoff or not starred["pageInfo"]["hasNextPage"]:
            break
        cursor = starred["pageInfo"]["endCursor"]
        time.sleep(client.rate_limit_delay)

    all_stars = merge_records(base, "stars", all_stars, lambda row: (row["name"], row["starred_at"]))
    for entry in all_stars:
        by_month[entry["starred_at"][:7]].append(entry)

    for month, entries in sorted(by_month.items()):
        frontmatter: dict[str, Any] = {
            "period": month,
            "category": "stars",
            "total": len(entries),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        lines = [f"## Stars — {month}", ""]
        for e in sorted(entries, key=lambda x: x["starred_at"], reverse=True):
            topic_str = ", ".join(e["topics"]) if e["topics"] else ""
            lines.append(f"### [{e['name']}]({e['url']})")
            lines.append(f"- **Starred:** {e['starred_at'][:10]}")
            lines.append(f"- **Language:** {e['language']}")
            lines.append(f"- **Stars:** {e.get('stars', 0):,}")
            if e["description"]:
                lines.append(f"- **Description:** {e['description']}")
            if topic_str:
                lines.append(f"- **Topics:** {topic_str}")
            lines.append("")
        write_md(base / "stars" / f"{month}.md", frontmatter, "\n".join(lines))

    typer.echo(f"✓  Stars: {len(all_stars)} starred repos across {len(by_month)} months")
    return all_stars


# ---------------------------------------------------------------------------
# 6. Issues
# ---------------------------------------------------------------------------

_ISSUE_QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    issues(
      first: 50
      after: $after
      orderBy: {field: UPDATED_AT, direction: DESC}
    ) {
      pageInfo { hasNextPage endCursor }
      nodes {
        id
        number
        title
        state
        createdAt
        updatedAt
        closedAt
        url
        body
        repository { id nameWithOwner isPrivate visibility }
        labels(first: 10) { nodes { name } }
        comments(first: 10) {
          nodes {
            body
            createdAt
            author { login }
          }
        }
      }
    }
  }
}
"""


def extract_issues(
    client: GitHubClient, base: Path, login: str, since: datetime
) -> list[dict]:
    """사용자가 생성한 이슈를 월별 MD 파일로 수집한다."""
    typer.echo("→  Extracting issues…")
    cursor: Optional[str] = None
    issues: list[dict] = []
    page = 0

    while True:
        variables: dict[str, Any] = {"login": login}
        if cursor:
            variables["after"] = cursor

        data = client.graphql(_ISSUE_QUERY, variables)
        if not data:
            raise GitHubAPIError("Missing GraphQL collection response")

        page_data = data["user"]["issues"]
        nodes = page_data["nodes"]

        reached_cutoff = False
        for node in nodes:
            updated = _iso_to_dt(node.get("updatedAt", node["createdAt"]))
            if updated < since:
                reached_cutoff = True
                break
            issues.append(node)

        page += 1
        typer.echo(f"   page {page}: {len(issues)} issues so far")

        if reached_cutoff or not page_data["pageInfo"]["hasNextPage"]:
            break
        cursor = page_data["pageInfo"]["endCursor"]
        time.sleep(client.rate_limit_delay)

    issues = merge_records(base, "issues", issues, lambda row: (row["repository"]["nameWithOwner"], row["number"]))

    # 월별 그룹핑
    by_month: dict[str, list[dict]] = defaultdict(list)
    for issue in issues:
        month = issue["createdAt"][:7]
        by_month[month].append(issue)

    for month, entries in sorted(by_month.items()):
        frontmatter: dict[str, Any] = {
            "period": month,
            "category": "issues",
            "total": len(entries),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        lines = [f"## Issues — {month}", ""]
        for e in sorted(entries, key=lambda x: x["createdAt"]):
            labels = [l["name"] for l in e.get("labels", {}).get("nodes", [])]
            label_str = f" [{', '.join(labels)}]" if labels else ""
            repo = e["repository"]["nameWithOwner"]
            lines.append(f"### #{e['number']}: {e['title']}{label_str}")
            lines.append(f"- **Repo:** {repo}")
            lines.append(f"- **State:** {e['state']}")
            lines.append(f"- **Created:** {e['createdAt'][:10]}")
            if e.get("closedAt"):
                lines.append(f"- **Closed:** {e['closedAt'][:10]}")
            if e.get("body", "").strip():
                lines.append(f"\n{e['body'].strip()[:300]}")

            comments = e.get("comments", {}).get("nodes", [])
            if comments:
                lines.append("")
                lines.append("**Comments:**")
                for c in comments:
                    author = (c.get("author") or {}).get("login", "unknown")
                    lines.append(f"- **{author}** ({c['createdAt'][:10]}): {c['body'].strip()[:200]}")
            lines.append("")

        write_md(base / "issues" / f"{month}.md", frontmatter, "\n".join(lines))

    typer.echo(f"✓  Issues: {len(issues)} issues across {len(by_month)} months")
    return issues


# ---------------------------------------------------------------------------
# 7. Code Reviews (as reviewer)
# ---------------------------------------------------------------------------

_REVIEW_CONTRIBUTIONS_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!, $after: String) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      pullRequestReviewContributions(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          occurredAt
          pullRequestReview {
            id
            state
            createdAt
            body
            pullRequest {
              title
              number
              url
              repository { id nameWithOwner isPrivate visibility }
            }
          }
        }
      }
    }
  }
}
"""


def extract_reviews(
    client: GitHubClient, base: Path, login: str, since: datetime
) -> list[dict]:
    """다른 사람 PR에 남긴 코드 리뷰를 월별 MD 파일로 수집한다."""
    typer.echo("→  Extracting code reviews…")
    reviews: list[dict] = []
    now = datetime.now(timezone.utc)

    window_start = since
    while window_start < now:
        window_end = min(window_start + timedelta(days=365), now)
        cursor = None
        while True:
            variables: dict[str, Any] = {
                "login": login,
                "from": window_start.isoformat(),
                "to": window_end.isoformat(),
            }
            if cursor:
                variables["after"] = cursor

            data = client.graphql(_REVIEW_CONTRIBUTIONS_QUERY, variables)
            if not data:
                raise GitHubAPIError("Missing GraphQL collection response")

            contributions = data["user"]["contributionsCollection"]["pullRequestReviewContributions"]
            nodes = contributions["nodes"]

            for node in nodes:
                occurred = _iso_to_dt(node["occurredAt"])
                if occurred < since:
                    continue
                review = node["pullRequestReview"]
                pr = review["pullRequest"]
                reviews.append({
                    "id": review.get("id") or f"{pr['url']}@{node['occurredAt']}",
                    "date": node["occurredAt"],
                    "state": review["state"],
                    "body": review.get("body", ""),
                    "pr_title": pr["title"],
                    "pr_number": pr["number"],
                    "pr_url": pr["url"],
                    "repository": pr["repository"]["nameWithOwner"],
                })

            if not contributions["pageInfo"]["hasNextPage"]:
                break
            cursor = contributions["pageInfo"]["endCursor"]
            time.sleep(client.rate_limit_delay)

        window_start = window_end

    reviews = merge_records(base, "reviews", reviews, lambda row: row["id"])

    # 월별 그룹핑
    by_month: dict[str, list[dict]] = defaultdict(list)
    for r in reviews:
        month = r["date"][:7]
        by_month[month].append(r)

    for month, entries in sorted(by_month.items()):
        frontmatter: dict[str, Any] = {
            "period": month,
            "category": "reviews",
            "total": len(entries),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        lines = [f"## Code Reviews — {month}", ""]
        for e in sorted(entries, key=lambda x: x["date"]):
            lines.append(f"- `{e['date'][:10]}` **{e['repository']}** PR #{e['pr_number']}: {e['pr_title']} [{e['state']}]")
            if e.get("body", "").strip():
                lines.append(f"  > {e['body'].strip()[:200]}")
        write_md(base / "reviews" / f"{month}.md", frontmatter, "\n".join(lines))

    typer.echo(f"✓  Code Reviews: {len(reviews)} reviews across {len(by_month)} months")
    return reviews


# ---------------------------------------------------------------------------
# 8. Projects
# ---------------------------------------------------------------------------

_PROJECT_QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    projectsV2(first: 50, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes {
        id
        number
        title
        shortDescription
        url
        createdAt
        updatedAt
        closed
        public
      }
    }
  }
}
"""


def extract_projects(client: GitHubClient, base: Path, login: str) -> list[dict]:
    typer.echo("→  Extracting GitHub Projects…")
    cursor: Optional[str] = None
    projects: list[dict] = []

    while True:
        variables: dict[str, Any] = {"login": login}
        if cursor:
            variables["after"] = cursor

        data = client.graphql(_PROJECT_QUERY, variables)
        if not data:
            raise GitHubAPIError("Missing GraphQL collection response")

        page_data = data["user"]["projectsV2"]
        projects.extend(page_data["nodes"])

        if not page_data["pageInfo"]["hasNextPage"]:
            break
        cursor = page_data["pageInfo"]["endCursor"]
        time.sleep(client.rate_limit_delay)

    for proj in projects:
        frontmatter: dict[str, Any] = {
            "project_number": proj["number"],
            "title": proj["title"],
            "url": proj["url"],
            "created_at": proj["createdAt"],
            "updated_at": proj["updatedAt"],
            "closed": proj["closed"],
            "public": proj["public"],
            "category": "project",
        }
        desc = proj.get("shortDescription") or ""
        body = f"## {proj['title']}\n\n{desc}" if desc else f"## {proj['title']}"
        safe_title = "".join(c if c.isalnum() or c in "-_" else "_" for c in proj["title"])
        write_md(
            base / "projects" / f"project_{proj['number']}_{safe_title}.md",
            frontmatter,
            body,
        )

    typer.echo(f"✓  Projects: {len(projects)} files written")
    return projects


# ---------------------------------------------------------------------------
# 7. Organizations
# ---------------------------------------------------------------------------


def extract_organizations(client: GitHubClient, base: Path, login: str) -> list[dict]:
    typer.echo("→  Extracting organizations…")
    data = client.rest("/user/orgs")
    if not isinstance(data, list):
        raise GitHubAPIError("Invalid organizations response")

    for org in data:
        frontmatter: dict[str, Any] = {
            "login": org.get("login", ""),
            "description": (org.get("description") or "").strip(),
            "url": org.get("url", ""),
            "repos_url": org.get("repos_url", ""),
            "category": "organization",
        }
        body = f"## {org.get('login', '')}\n\n{org.get('description', '') or ''}"
        write_md(
            base / "organizations" / f"{org.get('login', 'unknown')}.md",
            frontmatter,
            body,
        )

    typer.echo(f"✓  Organizations: {len(data)} files written")
    return data


# ---------------------------------------------------------------------------
# 9. User Profile
# ---------------------------------------------------------------------------

_PROFILE_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    bio
    company
    location
    websiteUrl
    twitterUsername
    avatarUrl
    isHireable
    createdAt
    updatedAt
    followers { totalCount }
    following { totalCount }
    repositories(ownerAffiliations: [OWNER]) { totalCount }
    gists { totalCount }
    socialAccounts(first: 10) {
      nodes { provider displayName url }
    }
    status {
      message
      emoji
    }
  }
}
"""


def extract_profile(
    client: GitHubClient, base: Path, login: str
) -> dict[str, Any]:
    """사용자 프로필 정보를 수집하여 profile.md에 저장한다."""
    typer.echo("→  Extracting user profile…")

    data = client.graphql(_PROFILE_QUERY, {"login": login})
    if not data or "user" not in data:
        raise GitHubAPIError("Could not fetch profile")

    user = data["user"]
    social = [
        {"provider": s["provider"], "name": s["displayName"], "url": s["url"]}
        for s in (user.get("socialAccounts") or {}).get("nodes", [])
    ]
    status = user.get("status") or {}

    frontmatter: dict[str, Any] = {
        "login": user["login"],
        "name": user.get("name") or "",
        "bio": (user.get("bio") or "").strip(),
        "company": user.get("company") or "",
        "location": user.get("location") or "",
        "website": user.get("websiteUrl") or "",
        "twitter": user.get("twitterUsername") or "",
        "avatar_url": user.get("avatarUrl") or "",
        "hireable": user.get("isHireable", False),
        "created_at": user.get("createdAt", ""),
        "followers": user.get("followers", {}).get("totalCount", 0),
        "following": user.get("following", {}).get("totalCount", 0),
        "public_repos": user.get("repositories", {}).get("totalCount", 0),
        "gists": user.get("gists", {}).get("totalCount", 0),
        "category": "profile",
    }

    body_lines = [f"## {user.get('name') or login}", ""]
    if user.get("bio"):
        body_lines.append(f"> {user['bio'].strip()}")
        body_lines.append("")
    body_lines.append(f"- **Location**: {user.get('location') or 'N/A'}")
    body_lines.append(f"- **Company**: {user.get('company') or 'N/A'}")
    if user.get("websiteUrl"):
        body_lines.append(f"- **Website**: {user['websiteUrl']}")
    body_lines.append(f"- **GitHub since**: {user.get('createdAt', '')[:10]}")
    body_lines.append(f"- **Followers**: {frontmatter['followers']} | **Following**: {frontmatter['following']}")
    body_lines.append(f"- **Public repos**: {frontmatter['public_repos']} | **Gists**: {frontmatter['gists']}")
    if user.get("isHireable"):
        body_lines.append(f"- **Hireable**: Yes")
    if status.get("message"):
        body_lines.append(f"- **Status**: {status.get('emoji', '')} {status['message']}")
    if social:
        body_lines.append("")
        body_lines.append("### Social Accounts")
        for s in social:
            body_lines.append(f"- **{s['provider']}**: [{s['name']}]({s['url']})")

    write_md(base / "profile.md", frontmatter, "\n".join(body_lines))
    typer.echo(f"✓  Profile: {login}")
    return user


# ---------------------------------------------------------------------------
# 10. Pinned Repositories
# ---------------------------------------------------------------------------

_PINNED_QUERY = """
query($login: String!) {
  user(login: $login) {
    pinnedItems(first: 6, types: [REPOSITORY]) {
      nodes {
        ... on Repository {
          name
          description
          url
          primaryLanguage { name }
          stargazerCount
          forkCount
          repositoryTopics(first: 10) { nodes { topic { name } } }
          isPrivate visibility
          homepageUrl
        }
      }
    }
  }
}
"""


def extract_pinned_repos(
    client: GitHubClient, base: Path, login: str
) -> list[dict]:
    """사용자가 핀한 레포지토리(최대 6개)를 수집한다."""
    typer.echo("→  Extracting pinned repositories…")

    data = client.graphql(_PINNED_QUERY, {"login": login})
    if not data or "user" not in data:
        raise GitHubAPIError("Could not fetch pinned repos")

    nodes = data["user"]["pinnedItems"]["nodes"]
    if not nodes:
        typer.echo("✓  Pinned Repos: 0 (none pinned)")
        return []

    pinned_list = []
    body_lines = ["## Pinned Repositories", ""]

    for i, repo in enumerate(nodes, 1):
        lang = (repo.get("primaryLanguage") or {}).get("name", "")
        topics = [t["topic"]["name"] for t in repo.get("repositoryTopics", {}).get("nodes", [])]
        languages = _fetch_language_breakdown(client, *repository_name(repo, login).split("/", 1))

        pinned_list.append({
            "name": repo["name"],
            "description": repo.get("description") or "",
            "url": repo.get("url", ""),
            "language": lang,
            "languages": languages,
            "stars": repo.get("stargazerCount", 0),
            "forks": repo.get("forkCount", 0),
            "topics": topics,
            "homepage": repo.get("homepageUrl") or "",
        })

        body_lines.append(f"### {i}. [{repo['name']}]({repo.get('url', '')})")
        if repo.get("description"):
            body_lines.append(f"> {repo['description']}")
        body_lines.append("")
        body_lines.append(f"- **Language**: {lang or 'N/A'}")
        if languages:
            body_lines.append(f"- **Breakdown**: {', '.join(languages[:5])}")
        body_lines.append(f"- **Stars**: {repo.get('stargazerCount', 0)} | **Forks**: {repo.get('forkCount', 0)}")
        if topics:
            body_lines.append(f"- **Topics**: {', '.join(topics)}")
        if repo.get("homepageUrl"):
            body_lines.append(f"- **Homepage**: {repo['homepageUrl']}")
        body_lines.append("")
        time.sleep(client.rate_limit_delay)

    frontmatter: dict[str, Any] = {
        "category": "pinned",
        "total": len(pinned_list),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    write_md(base / "pinned.md", frontmatter, "\n".join(body_lines))
    typer.echo(f"✓  Pinned Repos: {len(pinned_list)} repos")
    return pinned_list


# ---------------------------------------------------------------------------
# 11. Contribution Calendar
# ---------------------------------------------------------------------------

_CALENDAR_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            weekday
          }
        }
      }
      totalCommitContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      totalIssueContributions
      totalRepositoryContributions
      restrictedContributionsCount
    }
  }
}
"""


def extract_contribution_calendar(
    client: GitHubClient, base: Path, login: str, since: datetime
) -> dict[str, Any]:
    """Contribution calendar(잔디) 데이터를 수집한다. GitHub API는 최대 1년 범위만 허용."""
    typer.echo("→  Extracting contribution calendar…")

    now = datetime.now(timezone.utc)
    # GitHub API는 contributionsCollection에 최대 1년 범위만 허용
    earliest = max(since, now - timedelta(days=365))

    data = client.graphql(_CALENDAR_QUERY, {
        "login": login,
        "from": earliest.isoformat(),
        "to": now.isoformat(),
    })
    if not data or "user" not in data:
        raise GitHubAPIError("Could not fetch contribution calendar")

    collection = data["user"]["contributionsCollection"]
    calendar = collection["contributionCalendar"]

    # 일별 데이터 평탄화
    days: list[dict[str, Any]] = []
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            if day["contributionCount"] > 0:
                days.append(day)

    # 통계 계산
    total = calendar["totalContributions"]
    counts = [d["contributionCount"] for d in days]
    max_streak = _calc_streak(calendar["weeks"])
    current_streak = _calc_current_streak(calendar["weeks"])

    stats = {
        "total_contributions": total,
        "active_days": len(days),
        "max_daily": max(counts) if counts else 0,
        "avg_daily": round(total / 365, 1),
        "max_streak": max_streak,
        "current_streak": current_streak,
        "commits": collection.get("totalCommitContributions", 0),
        "pull_requests": collection.get("totalPullRequestContributions", 0),
        "reviews": collection.get("totalPullRequestReviewContributions", 0),
        "issues": collection.get("totalIssueContributions", 0),
        "repos_created": collection.get("totalRepositoryContributions", 0),
        "private_contributions": collection.get("restrictedContributionsCount", 0),
    }

    # 월별 집계
    monthly: dict[str, int] = defaultdict(int)
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            month = day["date"][:7]
            monthly[month] += day["contributionCount"]

    # 요일별 집계
    weekday_names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    by_weekday: dict[int, int] = defaultdict(int)
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            by_weekday[day["weekday"]] += day["contributionCount"]

    frontmatter: dict[str, Any] = {
        "category": "contribution_calendar",
        "total_contributions": total,
        "active_days": len(days),
        "max_streak": max_streak,
        "current_streak": current_streak,
        "period_from": earliest.strftime("%Y-%m-%d"),
        "period_to": now.strftime("%Y-%m-%d"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    body_lines = ["## Contribution Calendar", ""]
    body_lines.append("### Summary")
    body_lines.append("")
    body_lines.append(f"- **Total contributions**: {total}")
    body_lines.append(f"- **Active days**: {len(days)} / 365")
    body_lines.append(f"- **Max streak**: {max_streak} days")
    body_lines.append(f"- **Current streak**: {current_streak} days")
    body_lines.append(f"- **Max daily**: {stats['max_daily']}")
    body_lines.append(f"- **Avg daily**: {stats['avg_daily']}")
    body_lines.append("")
    body_lines.append("### Breakdown")
    body_lines.append("")
    body_lines.append(f"- Commits: {stats['commits']}")
    body_lines.append(f"- Pull Requests: {stats['pull_requests']}")
    body_lines.append(f"- Reviews: {stats['reviews']}")
    body_lines.append(f"- Issues: {stats['issues']}")
    body_lines.append(f"- Repositories created: {stats['repos_created']}")
    if stats['private_contributions'] > 0:
        body_lines.append(f"- Private contributions: {stats['private_contributions']}")
    body_lines.append("")

    body_lines.append("### Monthly")
    body_lines.append("")
    body_lines.append("| Month | Contributions |")
    body_lines.append("|---|---|")
    for month in sorted(monthly.keys()):
        bar = "█" * min(monthly[month] // 5, 30)
        body_lines.append(f"| {month} | {monthly[month]} {bar} |")
    body_lines.append("")

    body_lines.append("### By Weekday")
    body_lines.append("")
    for wd in range(7):
        body_lines.append(f"- **{weekday_names[wd]}**: {by_weekday[wd]}")

    write_md(base / "contributions.md", frontmatter, "\n".join(body_lines))
    typer.echo(f"✓  Contribution Calendar: {total} contributions, {max_streak}-day max streak")
    return stats


def _calc_streak(weeks: list[dict]) -> int:
    """최장 연속 기여 일수를 계산한다."""
    max_streak = 0
    current = 0
    for week in weeks:
        for day in week["contributionDays"]:
            if day["contributionCount"] > 0:
                current += 1
                max_streak = max(max_streak, current)
            else:
                current = 0
    return max_streak


def _calc_current_streak(weeks: list[dict]) -> int:
    """현재 연속 기여 일수를 계산한다 (오늘부터 역순)."""
    all_days = []
    for week in weeks:
        for day in week["contributionDays"]:
            all_days.append(day)
    streak = 0
    for day in reversed(all_days):
        if day["contributionCount"] > 0:
            streak += 1
        else:
            break
    return streak
