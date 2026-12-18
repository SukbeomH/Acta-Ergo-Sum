"""Author and release a separate, reviewed description of the work."""
from collections import defaultdict
import json
from pathlib import Path
import re

import typer

from . import experience
from . import candidates, discovery
from .cli import opened, safe, save_edit, show
from .experience_formats import format_experiences

app = typer.Typer(no_args_is_help=True, help="Generalize private contributions into reviewed technical experiences.")


@app.command()
@safe
def scan(ctx: typer.Context, project: list[str] = typer.Option(..., "--project"),
         limit: int = typer.Option(10, min=1, max=100),
         model: Path | None = typer.Option(None, "--model", exists=True, dir_okay=False)):
    """Analyze recent authored changes in explicitly selected private projects."""
    from .mining import scan as scan_projects
    result = scan_projects(opened(ctx), project, limit, model)
    show(result)
    if result["failed"] or result["model_failed"] or result["association_failed"]:
        raise typer.Exit(1)


@app.command("candidates")
@safe
def suggestions(ctx: typer.Context, grouped: bool = typer.Option(False, "--grouped")):
    """List unconfirmed suggestions or common skills across projects."""
    p = opened(ctx)
    show(candidates.groups(p) if grouped else candidates.list_candidates(p))


@app.command()
@safe
def shortlist(ctx: typer.Context, limit: int | None = typer.Option(None, "--limit", min=1),
              skill: str | None = typer.Option(None, "--skill"),
              include_reviewed: bool = typer.Option(False, "--include-reviewed")):
    """Rank one representative per similar problem and solution for private review."""
    from .shortlist import shortlist as rank
    show(rank(opened(ctx), limit=limit, skill=skill, include_reviewed=include_reviewed))


@app.command()
@safe
def gaps(ctx: typer.Context):
    """Explain uncovered commits before the extra rules in the latest scan."""
    show(discovery.report(opened(ctx), gaps=True))


@app.command()
@safe
def coverage(ctx: typer.Context):
    """Compare unique commit counts across discovery stages."""
    show(discovery.report(opened(ctx)))


@app.command()
@safe
def codex(ctx: typer.Context, discover: bool = typer.Option(False, "--discover"),
          review: Path | None = typer.Option(None, "--apply", exists=True, dir_okay=False)):
    """Print a sanitized packet for this Codex session or import its reviewed JSON."""
    from . import codex_review
    p = opened(ctx)
    if discover:
        if review is not None:
            raise ValueError("Use --discover separately from --apply")
        show(discovery.packet(p))
        return
    if review is None:
        show(codex_review.packet(p))
        return
    try:
        data = json.loads(review.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("Cannot read Codex review JSON") from None
    apply = discovery.apply if isinstance(data, dict) and "discoveries" in data else codex_review.apply_review
    show({"candidate_ids": apply(p, data)})


@app.command()
@safe
def trace(ctx: typer.Context, candidate_id: str):
    """Local review only. Includes private commit and pull request links."""
    show(candidates.details(opened(ctx), candidate_id))


@app.command()
@safe
def adopt(ctx: typer.Context, candidate_id: str, role: str = typer.Option(..., "--role"),
          scope: str = typer.Option(..., "--scope")):
    """Create an unconfirmed private claim with your own role and individual/team scope."""
    p = opened(ctx)
    typer.echo(candidates.promote(p, candidate_id, role, scope, p.revision))


@app.command()
@safe
def start(ctx: typer.Context):
    """Select evidence by number and write a private claim interactively."""
    from .wizard import start as run_wizard
    run_wizard(ctx)


@app.command()
@safe
def discover(ctx: typer.Context, project: str = typer.Option(..., "--project")):
    """List local evidence and claim candidates without printing raw source text."""
    p = opened(ctx)
    if not any(row["id"] == project and row["selected"] for row in p.projects()):
        raise ValueError("Select a project first")
    show({"evidence": [{"id": e["id"], "kind": e["kind"], "availability": e["availability"]}
                       for e in p.evidence(project) if e["kind"] != "project"],
          "claims": [row for row in p.reviews() if row["project_id"] == project]})


@app.command()
@safe
def create(ctx: typer.Context, claim: str = typer.Option(..., "--claim")):
    """Seed a separate local draft from the confirmed claim, withholding risky fields."""
    p = opened(ctx)
    typer.echo(experience.create(p, claim, p.revision))


@app.command("list")
@safe
def list_experiences(ctx: typer.Context):
    """Check which experiences need attention after refreshing sources."""
    _, state = opened(ctx).store.read()
    views = (experience.inspect_state(state, key) for key in state.get("experiences", {}))
    show([{k: v[k] for k in ("id", "claim_id", "state", "blocking")} for v in views])


@app.command()
@safe
def document(ctx: typer.Context, experience_id: str):
    """Print local editor JSON. It may include unreviewed text."""
    view = experience.inspect(opened(ctx), experience_id)
    show({"experience_id": experience_id, "workspace_revision": view["revision"], "content": view["content"]})


@app.command()
@safe
def edit(ctx: typer.Context, experience_id: str, file: Path | None = typer.Option(None, "--file"),
         patch: Path | None = typer.Option(None, "--patch", help="Explicit local unified diff for logic and test hints."),
         model: Path | None = typer.Option(None, "--model", help="Local GGUF model for offline suggestions.")):
    """Edit the generalized copy. Never update the original evidence."""
    p = opened(ctx)
    view = experience.inspect(p, experience_id)
    initial = {"experience_id": experience_id, "workspace_revision": view["revision"], "content": view["content"]}
    if patch or model:
        if file:
            raise ValueError("Use the editor for local suggestions, or supply --file alone")
        from .experience_analysis import analyze
        claim = p.claim_review(view["claim_id"])
        if claim["revision"] != view["revision"] or claim["state"] != "confirmed":
            raise ValueError("Review the source claim first")
        changes = analyze(claim["claim"], patch, model)
        if not changes:
            raise ValueError("No suggestions found in the selected material")
        if model:
            revision, state = p.store.read()
            if revision != view["revision"]:
                raise ValueError("Experience changed during analysis. Reload before editing.")
            proposed = view["content"] | changes
            if errors := experience.check_proposal(state, experience_id, proposed):
                raise ValueError("; ".join(errors))
            initial["content"] = proposed
        else:
            show(changes)
        typer.echo("로컬 제안입니다. 원문과 대조하고 본인이 확인한 내용만 저장하세요.")

    def save(doc, revision):
        if (doc.keys() != initial.keys() or doc["experience_id"] != experience_id
                or type(doc["workspace_revision"]) is not int
                or doc["workspace_revision"] != revision):
            raise ValueError("Reload the current document for this experience before editing")
        experience.edit(p, experience_id, doc["content"], revision)

    save_edit(p, initial, file, view["revision"], save)


@app.command()
@safe
def check(ctx: typer.Context, experience_id: str):
    """Report blocking reasons without exposing matches."""
    view = experience.inspect(opened(ctx), experience_id)
    show({"state": view["state"], "blocking": view["blocking"]})
    if view["blocking"]:
        raise typer.Exit(1)


@app.command()
@safe
def review(ctx: typer.Context, experience_id: str):
    """Approve only the exact displayed text. Source disclosure remains unchanged."""
    p = opened(ctx)
    view = experience.inspect(p, experience_id)
    typer.echo(f"로컬 근거 확인 명령 · acta portfolio claim review {view['claim_id']} --show", err=True)
    if view["blocking"]:
        raise ValueError("; ".join(view["blocking"]))
    typer.echo(view["document"])
    typer.confirm("팀 성과와 본인 역할을 구분하고 해결 방법과 결과를 근거와 대조했나요?", abort=True)
    typer.confirm("회사·고객·업무 규칙 등 식별 정보와 기밀을 제외하고 이 문장을 공개해도 되나요?", abort=True)
    experience.confirm(p, experience_id, view["revision"], view["digest"])
    typer.echo("Experience approved")


@app.command()
@safe
def preview(ctx: typer.Context, experience_id: str, format: str = typer.Option("portfolio", "--format"),
            include: list[str] = typer.Option([], "--include")):
    """Preview the release text only. Use document for unreviewed local editing."""
    _, state = opened(ctx).store.read()
    items = [experience.approved_content(state, key) for key in dict.fromkeys([experience_id, *include])]
    typer.echo(format_experiences(items, format), nl=False)


@app.command()
@safe
def export(ctx: typer.Context, experience_id: str, output: Path = typer.Option(..., "--output"),
           format: str = typer.Option("portfolio", "--format"), include: list[str] = typer.Option([], "--include")):
    """Write portfolio, resume or interview Markdown without a source manifest."""
    typer.echo(str(experience.export(opened(ctx), experience_id, output, format=format, additional=tuple(include))))


@app.command()
@safe
def groups(ctx: typer.Context):
    """Find reviewed experiences across different projects by shared skill."""
    _, state = opened(ctx).store.read()
    groups = defaultdict(dict)
    for key in state.get("experiences", {}):
        view = experience.inspect_state(state, key)
        if view["state"] == "confirmed":
            for skill in re.split(r"[,·，]", view["content"]["skills"]):
                if skill.strip():
                    groups[skill.strip().casefold()][key] = view["project_id"]
    show([{"skill": skill, "experiences": list(keys)} for skill, keys in sorted(groups.items())
          if len(set(keys.values())) > 1])


@app.command()
@safe
def polish(ctx: typer.Context, experience_id: str, model: str = typer.Option(..., "--model")):
    """Optionally send the approved public copy to Anthropic after reviewing the request."""
    p = opened(ctx)
    revision, state = p.store.read()
    view = experience.inspect_state(state, experience_id, revision)
    public = experience.approved_content(state, experience_id)
    prompt = ("Edit this Korean experience for clarity. Return a single JSON object with the same keys. "
              "Do not add facts, metrics, names or links.\n" + json.dumps(public, ensure_ascii=False))
    request = {"model": model, "max_tokens": 2048, "messages": [{"role": "user", "content": prompt}]}
    typer.echo("Anthropic · https://api.anthropic.com/v1/messages")
    show(request)
    typer.confirm("위 내용만 외부 서비스로 전송할까요?", abort=True)
    if experience.inspect(p, experience_id) != view:
        raise ValueError("Experience changed; review the request again")
    from .polish import suggest
    proposal = suggest(request, public)
    if public["role"] != view["content"]["role"]:
        proposal["role"] = view["content"]["role"]
    if errors := experience.check_proposal(state, experience_id, proposal):
        raise ValueError("; ".join(errors))
    show(proposal)
    typer.confirm("수정안을 미확인 버전으로 저장할까요?", abort=True)
    experience.edit(p, experience_id, proposal, view["revision"])
