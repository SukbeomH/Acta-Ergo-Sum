"""Job-specific selections of approved material. Job text stays in the workspace."""
from __future__ import annotations

import json
from pathlib import Path

import typer

from .cli import opened, safe, save_edit, show
from .experience import inspect_state, write_public_document
from .workspace import Portfolio, _current, _text, identifier

app = typer.Typer(no_args_is_help=True, help="Match job requirements to reviewed public material.")


def _resolve(state: dict, item: dict) -> tuple[str, str]:
    if not isinstance(item, dict) or not all(isinstance(v, str) and v for v in item.values()):
        raise ValueError("Each item needs string IDs")
    if item.keys() == {"experience_id"}:
        view = inspect_state(state, item["experience_id"])
        if view["state"] != "confirmed" or view["blocking"]:
            raise ValueError("Experience needs review")
        return view["digest"], view["document"].strip()
    if item.keys() != {"draft_id", "block_id"}:
        raise ValueError("Provide experience_id or both draft_id and block_id")
    draft_id = item["draft_id"]
    draft = state["drafts"][draft_id]
    ids = [block["id"] for block in _current(draft)["payload"]["blocks"]]
    if ids.count(item["block_id"]) != 1:
        raise ValueError("Select one existing block from this draft")
    plan = Portfolio._prepare(state, draft_id, tuple(key for key in ids if key != item["block_id"]))
    manifest = json.loads(plan.manifest)
    label = "팀 성과" if any(c["scope"] == "team" for c in manifest["claims"]) else "개인 기여"
    return plan.dependency_digest, f"## {manifest['project']}\n\n- **{label}** {manifest['blocks'][0]['text']}"


def _get(state: dict, key: str) -> dict:
    return state.get("applications", {})[key]


@app.command("add")
@safe
def add(ctx: typer.Context, title: str = typer.Option(...), job_file: Path = typer.Option(...)):
    """Start with one editable requirement per non-empty line."""
    p = opened(ctx)
    job = job_file.read_text(encoding="utf-8")
    requirements = [{"text": line.strip(), "items": [], "partial": False}
                    for line in job.splitlines() if line.strip()]
    if not requirements:
        raise ValueError("Job description is empty")
    key = identifier("app")

    def insert(state):
        state.setdefault("applications", {})[key] = {
            "title": _text(title, "title"), "job": job, "requirements": requirements, "bindings": []}

    p.store.change(p.revision, insert)
    typer.echo(key)


@app.command("list")
@safe
def listing(ctx: typer.Context):
    """List local applications."""
    _, state = opened(ctx).store.read()
    show([{"id": k, "title": a["title"]} for k, a in state.get("applications", {}).items()])


def _document(p, key):
    revision, state = p.store.read()
    return {"workspace_revision": revision, "application_id": key, "requirements": _get(state, key)["requirements"]}


@app.command("document")
@safe
def document(ctx: typer.Context, application_id: str):
    """Print local mapping JSON for edit --file. Contains private job requirements."""
    show(_document(opened(ctx), application_id))


@app.command("edit")
@safe
def edit(ctx: typer.Context, application_id: str, file: Path | None = typer.Option(None)):
    """Link ordered items by experience_id or draft_id and block_id."""
    p = opened(ctx)
    initial = _document(p, application_id)

    def save(doc, revision):
        if (doc.get("application_id") != application_id or type(doc.get("workspace_revision")) is not int
                or doc["workspace_revision"] != revision):
            raise ValueError("Reload the current application document before editing")
        rows = doc.get("requirements")
        if not isinstance(rows, list) or not rows:
            raise ValueError("Provide a nonempty requirements list")

        def bind(state):
            entry = _get(state, application_id)
            requirements, bindings = [], []
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("items"), list):
                    raise ValueError("Each requirement needs text and an items list")
                partial = row.get("partial", False)
                if type(partial) is not bool:
                    raise ValueError("partial must be a boolean")
                requirements.append({"text": _text(row.get("text"), "text"), "partial": partial, "items": row["items"]})
                bindings.extend(_resolve(state, item)[0] for item in row["items"])
            entry.update(requirements=requirements, bindings=bindings)

        p.store.change(revision, bind)

    save_edit(p, initial, file, initial["workspace_revision"], save)


def _evaluate(state, key):
    entry = _get(state, key)
    bindings = iter(entry["bindings"])
    sections, coverage = {}, []
    for row in entry["requirements"]:
        status = "partial" if row["partial"] else "matched"
        if not row["items"]:
            status = "unverified"
        for item in row["items"]:
            previous = next(bindings, None)
            try:
                current, section = _resolve(state, item)
            except (KeyError, ValueError):
                status = "needs_review"
                continue
            if current != previous:
                status = "needs_review"
            sections[current] = section
        coverage.append({"text": row["text"], "status": status})
    return coverage, sections


@app.command("gaps")
@safe
def gaps(ctx: typer.Context, application_id: str):
    """Show private requirement coverage and stale selections."""
    show(_evaluate(opened(ctx).store.read()[1], application_id)[0])


def _public(state, key):
    coverage, sections = _evaluate(state, key)
    if any(row["status"] == "needs_review" for row in coverage):
        raise ValueError("Selected material changed. Review gaps and edit the mapping again.")
    if not sections:
        raise ValueError("No approved material selected")
    return "\n\n".join(sections.values()) + "\n"


@app.command("preview")
@safe
def preview(ctx: typer.Context, application_id: str):
    """Show only the public Markdown."""
    typer.echo(_public(opened(ctx).store.read()[1], application_id), nl=False)


@app.command("export")
@safe
def export(ctx: typer.Context, application_id: str, output: Path = typer.Option(...)):
    """Write application.md without replacing an existing file."""
    p = opened(ctx)
    with p.store.transaction(write=True) as db:
        _, state = p.store.load(db)
        path = write_public_document(p, state, output, "application.md", _public(state, application_id))
    typer.echo(str(path))
