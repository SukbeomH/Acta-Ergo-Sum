"""Explicit repository collection with retained evidence on partial failures."""
from __future__ import annotations

import base64
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from acta.client import GitHubAPIError, GitHubClient
from acta.collection_export import CollectionExport, timestamp
from acta.extractors import extract_commits
from acta.storage import staged_output, merge_records, load_records

REPOSITORY = '''query($owner:String!,$name:String!) {
 repository(owner:$owner,name:$name) { id name nameWithOwner url description isPrivate visibility isFork
 primaryLanguage {name} defaultBranchRef {name target {... on Commit {oid}}} }
}'''
PULL_REQUESTS = '''query($owner:String!,$name:String!,$after:String) {
 repository(owner:$owner,name:$name) {
 pullRequests(first:100,after:$after,orderBy:{field:UPDATED_AT,direction:DESC}) {
 pageInfo {hasNextPage endCursor} nodes {id number title body state url createdAt updatedAt mergedAt closedAt
 author {login} repository {id nameWithOwner isPrivate visibility}} } }
}'''


def collect_selected(base: Path, names: list[str], days: int, *, skip_commits: bool = False,
                     skip_prs: bool = False, skip_readmes: bool = False) -> dict:
    names = list(dict.fromkeys(names))
    if not names or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+', n) or n.split('/')[-1] in {'.', '..'} for n in names):
        raise ValueError('Use --repo OWNER/NAME for each selected repository')
    if days <= 0:
        raise ValueError('Collection period must be positive')
    previous = json.loads((base / 'metadata.json').read_text()) if (base / 'metadata.json').exists() else {}
    if not isinstance(previous, dict) or (previous and not isinstance(previous.get("selected_repositories"), list)):
        raise ValueError("Invalid selected collection metadata or scope")
    if base.exists() and any(base.iterdir()) and not previous:
        raise ValueError('Choose an empty output or an existing selected collection')
    if previous and set(previous.get('selected_repositories', [])) != set(names):
        raise ValueError('Collection scope differs; choose another output directory')
    exporter = CollectionExport(base)
    client = GitHubClient(observer=exporter.observe)
    login = client.get_authenticated_user()
    if previous.get('github_user', login).lower() != login.lower():
        raise ValueError('Collection belongs to another GitHub user')
    since = datetime.now(timezone.utc) - timedelta(days=days)
    original_since = min(since, datetime.fromisoformat(previous.get('collection_since', since.isoformat())))
    failures, coverage, repos = {}, {}, []
    with staged_output(base) as staging:
        for folder in ('commits', 'readmes'):
            (staging / folder).mkdir(exist_ok=True)
        for name in names:
            owner, short = name.split('/')
            variables = {'owner': owner, 'name': short}
            stage = 'repository'
            completed = []
            try:
                repo = client.graphql(REPOSITORY, variables).get('repository')
                if not repo:
                    raise GitHubAPIError('Repository not available')
                repos.append(repo)
                exporter.project(repo, observed=True)
                completed.append(stage)
                stage = 'commits'
                if not skip_commits:
                    # An explicitly selected fork can contain the user's own contributions.
                    extract_commits(client, staging, login, [dict(repo, isFork=False)], since)
                    completed.append(stage)
                stage = 'pull_requests'
                if not skip_prs:
                    rows, cursor = [], None
                    seen_cursors = set()
                    while True:
                        data = client.graphql(PULL_REQUESTS, dict(variables, **({'after': cursor} if cursor else {})))
                        connection = (data.get('repository') or {}).get('pullRequests')
                        if not connection:
                            raise GitHubAPIError('Missing pull request response')
                        reached = False
                        for row in connection['nodes']:
                            if datetime.fromisoformat(row['updatedAt'].replace('Z', '+00:00')) < since:
                                reached = True
                                break
                            if (row.get('author') or {}).get('login', '').lower() == login.lower():
                                rows.append(row)
                                exporter.activity('pull_request', row, observed=True)
                        if reached or not connection['pageInfo']['hasNextPage']:
                            break
                        next_cursor = connection['pageInfo']['endCursor']
                        if not next_cursor or next_cursor in seen_cursors:
                            raise GitHubAPIError('Pull request pagination did not advance')
                        seen_cursors.add(next_cursor)
                        cursor = next_cursor
                    merge_records(staging, 'pull_requests', rows, lambda r: r['url'])
                    completed.append(stage)
                stage = 'readme'
                if not skip_readmes and repo.get('defaultBranchRef'):
                    sha = repo['defaultBranchRef']['target']['oid']
                    readme = client.rest(f'/repos/{name}/readme?ref={sha}', allow_missing=True)
                    if readme:
                        try:
                            text = base64.b64decode("".join(readme["content"].split()), validate=True).decode("utf-8")
                        except (AttributeError, KeyError, TypeError, ValueError) as exc:
                            raise GitHubAPIError("Invalid README content") from exc
                        (staging / 'readmes' / f'{owner}__{short}.md').write_text(text, encoding="utf-8")
                    completed.append(stage)
            except GitHubAPIError as exc:
                failures[name] = {'stage': stage, 'reason': str(exc)}
                for key, resource in exporter.resources.items():
                    parent = exporter.resources[resource['project_key']]
                    if parent['name'].lower() == name.lower() and key not in exporter.observations:
                        exporter.observations[key] = {'outcome': 'failed', 'at': timestamp(), 'reason': str(exc)}
            coverage[name] = {'state': 'skipped' if name in failures else 'completed',
                'pagination_complete': name not in failures, 'scope': name, 'since': since.isoformat(),
                'completed_stages': completed, 'commits': 'skipped' if skip_commits else 'default branch; authenticated author',
                'pull_requests': 'skipped' if skip_prs else 'authenticated author; updated since cutoff; all states'}
        exporter.finish(staging, login, repos,
            {category: load_records(staging, category) for category in ('commits', 'pull_requests')}, coverage)
        metadata = {'github_user': login, 'generated_at': timestamp(), 'collection_since': original_since.isoformat(),
            'selected_repositories': names, 'coverage': coverage, 'failures': failures,
            'branches': {r['nameWithOwner']: r.get('defaultBranchRef') for r in repos}}
        (staging / 'metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n')
    return metadata
