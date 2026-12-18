from copy import deepcopy
import json

import pytest

from acta.client import GitHubAPIError
from acta.selected import collect_selected
from acta.portfolio.source import read_snapshot
from acta.portfolio.workspace import Portfolio


class FakeGitHubClient:
    failures = set()
    calls = []

    def __init__(self, observer=None):
        self.observer = observer
        self.rate_limit_delay = 0

    def get_authenticated_user(self):
        self.observer('rest', '/user', {}, {'login': 'alice', 'node_id': 'USER'})
        return 'alice'

    def graphql(self, query, variables):
        name = variables['name']; self.calls.append((name, variables.get('after')))
        if name in self.failures: raise GitHubAPIError('timeout')
        repo = {'id': name, 'name': name, 'nameWithOwner': f'alice/{name}',
                'isPrivate': False, 'isFork': True, 'url': f'https://github.com/alice/{name}',
                'description': 'Demo', 'defaultBranchRef': None}
        if 'pullRequests' in query:
            page2 = variables.get('after') == 'next'
            number = 2 if page2 else 1
            rows = [{'id': f'{name}-pr-{number}', 'number': number, 'title': 'Work', 'body': 'Implemented',
                     'url': f'https://github.com/alice/{name}/pull/{number}', 'updatedAt': '2099-01-01T00:00:00Z',
                     'author': {'login': 'alice'}, 'repository': deepcopy(repo)}]
            rows.append(dict(rows[0], id='foreign', author={'login': 'someone'}))
            data = {'repository': {'pullRequests': {'nodes': rows, 'pageInfo': {'hasNextPage': not page2, 'endCursor': 'next' if not page2 else None}}}}
        elif 'history' in query:
            repo['defaultBranchRef'] = {'target': {'history': {'nodes': [
                {'oid': 'a'*40, 'message': 'Own commit', 'committedDate': '2099-01-01T00:00:00Z', 'author': {'user': {'login': 'alice'}}}],
                'pageInfo': {'hasNextPage': False, 'endCursor': None}}}}
            data = {'repository': repo}
        else:
            data = {'repository': repo}
        self.observer('graphql', query, variables, data)
        return data


@pytest.fixture
def fake(monkeypatch):
    FakeGitHubClient.failures = set(); FakeGitHubClient.calls = []
    monkeypatch.setattr('acta.selected.GitHubClient', FakeGitHubClient)
    return FakeGitHubClient


def test_selected_collection_pagination_authorship_and_retry(tmp_path, fake):
    base = tmp_path / 'collection'
    collect_selected(base, ['alice/one', 'alice/two'], 365, skip_readmes=True)
    first = read_snapshot(base)
    assert len(first.payload['resources']) == 8
    assert {n for n, _ in fake.calls} == {'one', 'two'}
    assert ('one', 'next') in fake.calls
    assert not any(r['key'] == 'github:foreign' for r in first.payload['resources'])
    p = Portfolio.create(tmp_path / 'workspace', source=base, snapshot=first)
    project = p.projects()[0]; p.select(project['id'], 'My selection', 'needs_review', p.revision)
    evidence = next(e for e in p.evidence(project['id']) if e['kind'] == 'pull_request')
    cid = p.edit_claim(project['id'], {'role': 'Author', 'statement': 'My words', 'evidence_ids': [evidence['id']]}, p.revision)
    did = p.create_draft(project['id'], p.revision, unreviewed=True)
    fake.failures = {'one'}
    result = collect_selected(base, ['alice/one', 'alice/two'], 365, skip_readmes=True)
    assert result['failures']['alice/one']['stage'] == 'repository'
    second = read_snapshot(base)
    assert len(second.payload['resources']) == 8
    assert any(o['outcome'] == 'failed' for o in second.payload['observations'].values())
    p.import_collection(second, p.revision)
    assert next(item for item in p.projects() if item['id'] == project['id'])['reason'] == 'My selection'
    assert p.draft_preview(did)['blocks'][0]['text'] == 'My words'
    assert p.claim_review(cid)['claim']['statement'] == 'My words'
    fake.failures = set()
    collect_selected(base, ['alice/one', 'alice/two'], 365, skip_readmes=True)
    assert len(read_snapshot(base).payload['resources']) == 8
    assert len(json.loads((base / '.records/pull_requests.json').read_text())) == 4


def test_scope_change_refused_without_touching_output(tmp_path, fake):
    base = tmp_path / 'collection'
    collect_selected(base, ['alice/one'], 365, skip_readmes=True)
    before = (base / 'portfolio-source.json').read_bytes()
    with pytest.raises(ValueError, match='scope'):
        collect_selected(base, ['alice/two'], 365)
    assert (base / 'portfolio-source.json').read_bytes() == before
    with pytest.raises(ValueError): collect_selected(tmp_path / 'bad', ['../oops'], 365)


def test_cli_partial_failure_and_scope_protection(tmp_path, fake):
    from typer.testing import CliRunner
    from acta.cli import app
    base = tmp_path / 'collection'
    fake.failures = {'one'}
    result = CliRunner().invoke(app, ['run', '--repo', 'alice/one', '--repo', 'alice/two', '--skip-readmes', '--output', str(base)])
    assert result.exit_code == 1
    assert 'alice/one' in result.output and 'timeout' in result.output
    assert (base / 'portfolio-source.json').is_file()
    before = (base / 'portfolio-source.json').read_bytes()
    result = CliRunner().invoke(app, ['run', '--output', str(base)])
    assert result.exit_code == 1 and 'selected scope' in result.output
    assert (base / 'portfolio-source.json').read_bytes() == before


def test_internal_visibility_remains_restricted_across_selected_refresh(tmp_path, fake, monkeypatch):
    original = fake.graphql

    def internal(self, query, variables):
        assert 'visibility' in query
        data = original(self, query, variables)
        repo = data['repository']
        repo['visibility'] = 'INTERNAL'
        for pr in repo.get('pullRequests', {}).get('nodes', []):
            pr['repository']['visibility'] = 'INTERNAL'
        self.observer('graphql', query, variables, data)
        return data

    base = tmp_path / 'selected'
    collect_selected(base, ['alice/one'], 365, skip_readmes=True)
    monkeypatch.setattr(fake, 'graphql', internal)
    collect_selected(base, ['alice/one'], 365, skip_readmes=True)
    records = read_snapshot(base).payload['resources']
    assert {r['kind'] for r in records} == {'project', 'commit', 'pull_request'}
    assert all(r['visibility'] == 'private' for r in records)


def test_selected_missing_commit_cursor_preserves_other_projects(tmp_path, fake, monkeypatch):
    original = fake.graphql

    def malformed(self, query, variables):
        if len(self.calls) > 12:
            pytest.fail("repeated the same commit page")
        data = original(self, query, variables)
        if variables["name"] == "one" and "history" in query:
            data["repository"]["defaultBranchRef"]["target"]["history"]["pageInfo"]["hasNextPage"] = True
        return data

    monkeypatch.setattr(fake, 'graphql', malformed)
    result = collect_selected(tmp_path / 'data', ['alice/one', 'alice/two'], 365, skip_readmes=True)
    assert result['failures']['alice/one']['stage'] == 'commits'
    assert result['coverage']['alice/two']['state'] == 'completed'


def test_selected_invalid_readme_is_a_partial_failure(tmp_path, fake, monkeypatch):
    original = fake.graphql

    def with_branch(self, query, variables):
        data = original(self, query, variables)
        if 'description' in query:
            data['repository']['defaultBranchRef'] = {'target': {'oid': 'a' * 40}}
        return data

    monkeypatch.setattr(fake, 'graphql', with_branch)
    monkeypatch.setattr(fake, 'rest', lambda *a, **kw: {'content': '/w=='}, raising=False)
    base = tmp_path / 'data'
    result = collect_selected(base, ['alice/one'], 365)
    assert result['failures']['alice/one']['stage'] == 'readme'
    assert len(read_snapshot(base).payload['resources']) == 4


def test_native_repo_metadata_in_cached_row_does_not_remove_provisional_parent(tmp_path):
    from acta.collection_export import CollectionExport
    export = CollectionExport()
    export.project({'nameWithOwner': 'alice/demo'}, observed=True)
    pr = {'repository': {'nameWithOwner': 'alice/demo', 'id': 'REPO'}, 'title': 'Demo',
          'url': 'https://github.com/alice/demo/pull/1'}
    result = export.finish(tmp_path, 'alice', [], {'pull_requests': [pr]}, {})
    assert {r["kind"] for r in result.payload["resources"]} == {"project", "pull_request"}


def test_probe_internal_repository_is_not_public():
    from acta.portfolio.probe import probe

    class Client:
        def rest(self, endpoint):
            return {"node_id": "REPO", "full_name": "alice/demo", "private": False, "visibility": "internal"}

    _, item = probe({"kind": "project", "source_key": "github:repo:alice/demo",
                     "locator": "https://github.com/alice/demo"}, Client())
    assert item["visibility"] == "private"
