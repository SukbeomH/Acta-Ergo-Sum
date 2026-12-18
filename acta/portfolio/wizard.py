"""Guided private authoring without exposing JSON or copying IDs."""
from __future__ import annotations

import json
import unicodedata

import typer

from . import experience
from .cli import opened
from .workspace import Portfolio


class _Proposal:
    """Stage the normal Portfolio operations on a detached SQLite snapshot."""

    def __init__(self, state):
        self.state = state

    def read(self):
        return 0, self.state

    def change(self, expected_revision, action):
        return action(self.state)


def _pick(label, options):
    for i, text in enumerate(options, 1):
        printable = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in text)
        typer.echo(f"{i}. {printable[:120]}", err=True)
    while True:
        choice = typer.prompt(label, type=int, err=True)
        if 1 <= choice <= len(options):
            return choice - 1
        typer.echo(f"1부터 {len(options)} 사이의 번호를 선택하세요.", err=True)


def _required(label):
    while True:
        value = typer.prompt(label, err=True).strip()
        if value:
            return value


def start(ctx: typer.Context):
    """Select evidence and prepare an unapproved experience in a local session."""
    p = opened(ctx)
    revision, state = p.store.read()
    staged = Portfolio(p.path)
    staged.store = _Proposal(state)
    projects = staged.projects()
    if not projects:
        raise ValueError("먼저 portfolio init --source 또는 refresh로 프로젝트를 불러오세요.")
    typer.echo("로컬 검토 전용입니다. 저장소 이름과 근거 원문이 화면에 표시됩니다.", err=True)
    project = projects[_pick("프로젝트 번호", [row["name"] for row in projects])]
    pid = project["id"]
    if not project["selected"]:
        staged.select(pid, "문제 해결 경험 작성", "private", staged.revision)
    evidence = [e for e in staged.evidence(pid)
                if e["kind"] in {"pull_request", "commit", "issue", "review", "manual"}
                and e["availability"] == "available" and e["last_observed_at"]
                and (e.get("last_attempt") or {}).get("outcome") != "failed"]
    if not evidence:
        raise ValueError("검토 가능한 근거가 없습니다. 수집 결과를 갱신하거나 portfolio claim edit로 직접 기록하세요.")
    labels = [f"{e['kind']} · {e['fields'].get('title') or e['fields'].get('pr_title') or e['excerpt']}"
              for e in evidence]
    source = evidence[_pick("근거 번호", labels)]
    typer.echo(json.dumps({"출처": source["locator"], "발췌": source["excerpt"]}, ensure_ascii=False), err=True)
    role = _required("본인 역할")
    scope = ("individual", "team")[_pick("기여 범위", ["개인 기여", "팀 성과"])]
    problem = _required("해결할 문제")
    action = _required("직접 수행한 해결 방법")
    result = typer.prompt("확인한 정성적 결과 (생략 가능)", default="", show_default=False, err=True).strip()
    statement = " ".join(part for part in (action, result) if part)
    cid = staged.edit_claim(pid, dict(scope=scope, role=role, problem=problem, action=action,
                                      result=result, statement=statement, disclosure="private",
                                      evidence_ids=[source["id"]]), staged.revision)
    review = staged.claim_review(cid)
    if review["blocking"]:
        raise ValueError(" · ".join(review["blocking"]) + " (측정 결과는 portfolio claim edit에서 근거와 함께 작성하세요.)")
    typer.echo(json.dumps(review["claim"], ensure_ascii=False, indent=2), err=True)
    if not typer.confirm("근거와 본인 기여를 확인하고 비공개로 저장할까요? 공개용 초안은 별도 검토가 필요합니다.", err=True):
        typer.echo("저장하지 않았습니다.", err=True)
        return
    staged.confirm_claim(cid, review["revision"], review["digest"])
    key = experience.create(staged, cid, staged.revision)
    p.store.change(revision, lambda current: current.update(state))
    typer.echo(f"미승인 초안 검토: acta portfolio experience edit {key}", err=True)
    typer.echo(key)
