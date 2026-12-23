"""skillab-hub command line (Typer). Every command prints numbered next-step suggestions."""

from __future__ import annotations

import functools
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import typer

from . import __version__
from .core import Hub
from .lint import suggest_description
from .model import Skill, SkillError, slugify

app = typer.Typer(
    help="SkilLab-hub: convert, catalogue, version and lint AI agent skills.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
    rich_markup_mode=None,
)


class Ctx:
    def __init__(self, home: str | None, as_json: bool) -> None:
        self.home = home
        self.json = as_json
        self._hub: Hub | None = None

    @property
    def hub(self) -> Hub:
        if self._hub is None:
            self._hub = Hub(self.home)
        return self._hub


def _version(value: bool) -> None:
    if value:
        typer.echo("skillab-hub %s" % __version__)
        raise typer.Exit()


@app.callback()
def main_options(
    ctx: typer.Context,
    home: str = typer.Option(None, "--home", envvar="SKILLAB_HUB_HOME",
                             help="Library folder (default ~/.skillab-hub)."),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable JSON output."),
    version: bool = typer.Option(False, "--version", callback=_version, is_eager=True, help="Show the version."),
) -> None:
    ctx.obj = Ctx(home, as_json)


def _print_suggestions(sugg: list[dict[str, Any]]) -> None:
    if not sugg:
        return
    typer.echo("\nNext:")
    for i, s in enumerate(sugg, 1):
        cmd = s.get("command")
        typer.echo("  %d) %s" % (i, s["text"]) + ("\n     $ %s" % cmd if cmd and cmd not in s["text"] else ""))


def emit(ctx: typer.Context, payload: dict[str, Any], human: Callable[[dict[str, Any]], str] | None = None) -> None:
    if ctx.obj.json:
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    text = human(payload) if human else ""
    if text:
        typer.echo(text)
    _print_suggestions(payload.get("suggestions") or [])


def guarded(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except SkillError as exc:
            typer.echo("error: %s" % exc, err=True)
            raise typer.Exit(1) from exc
    return wrapper


# --- library -------------------------------------------------------------------------

@app.command("add")
@guarded
def add_cmd(ctx: typer.Context, path: Path = typer.Argument(..., help="Skill folder, a folder of skills, or any "
                                                                       "supported format file."),
            version: str = typer.Option(None, "--version", "-v", help="Version to record (default: from the skill)."),
            bump: str = typer.Option(None, "--bump", help="major | minor | patch from the latest version."),
            message: str = typer.Option("", "--message", "-m", help="Changelog message."),
            from_fmt: str = typer.Option(None, "--from", help="Source format if not auto-detected."),
            force: bool = typer.Option(False, "--force", help="Overwrite an existing version.")) -> None:
    """Add a skill (or every skill in a folder) to the library."""
    res = ctx.obj.hub.add(path, version, bump, message, force, from_fmt)

    def human(r: dict[str, Any]) -> str:
        lines = []
        for a in r["added"]:
            lint = a["lint"]
            lines.append("added %s@%s%s  (lint: %d errors, %d warnings)" % (
                a["name"], a["version"], " (previous %s)" % a["previous"] if a["previous"] else "",
                lint["errors"], lint["warnings"]))
        return "\n".join(lines)
    emit(ctx, res, human)


@app.command("list")
@guarded
def list_cmd(ctx: typer.Context, tag: str = typer.Option(None, "--tag", help="Only skills with this tag.")) -> None:
    """List skills in the library."""
    res = ctx.obj.hub.list(tag)
    emit(ctx, res, lambda r: "\n".join("%-28s %-9s %s" % (s["name"], s["version"], s["description"][:80])
                                       for s in r["skills"]) or "The library is empty.")


@app.command("search")
@guarded
def search_cmd(ctx: typer.Context, query: list[str] = typer.Argument(..., help="Search words."),
               tag: str = typer.Option(None, "--tag"), limit: int = typer.Option(10, "--limit")) -> None:
    """Full-text search over names, descriptions, bodies and tags."""
    res = ctx.obj.hub.search(" ".join(query), tag, limit)

    def human(r: dict[str, Any]) -> str:
        if not r["results"]:
            return "No skills match '%s'." % r["query"]
        lines = []
        for h in r["results"]:
            lines.append("%s %s  [%d]%s\n    %s" % (h["name"], h["version"], h["score"],
                                                   "  (partial)" if h.get("partial") else "", h["description"][:100]))
        return "\n".join(lines)
    emit(ctx, res, human)


@app.command("show")
@guarded
def show_cmd(ctx: typer.Context, spec: str = typer.Argument(..., help="name or name@version"),
             body: bool = typer.Option(True, "--body/--no-body")) -> None:
    """Show a skill: description, versions, files, lint."""
    res = ctx.obj.hub.show(spec)

    def human(r: dict[str, Any]) -> str:
        s = r["skill"]
        out = ["%s  (versions: %s)" % (s["ref"], ", ".join(r["versions"])), s["description"]]
        if s["tags"]:
            out.append("tags: " + ", ".join(s["tags"]))
        if s["files"]:
            out.append("files: " + ", ".join(s["files"]))
        for i in r["lint"]:
            out.append("lint %s %s: %s" % (i["code"], i["severity"], i["message"]))
        if body:
            out += ["", s["body"]]
        return "\n".join(out)
    emit(ctx, res, human)


@app.command("versions")
@guarded
def versions_cmd(ctx: typer.Context, name: str) -> None:
    """Versions and changelog of a skill."""
    res = ctx.obj.hub.versions(name)
    emit(ctx, res, lambda r: "\n".join("%-9s %s  %s" % (c["version"], c["added"], c["message"]) for c in r["changelog"]))


app.command("changelog", help="Alias of 'versions'.")(versions_cmd)


@app.command("diff")
@guarded
def diff_cmd(ctx: typer.Context, a: str = typer.Argument(..., help="name, name@version"),
             b: str = typer.Argument(None, help="name@version (default: the previous/next version)")) -> None:
    """Diff two versions of a skill (or two skills)."""
    res = ctx.obj.hub.diff(a, b)

    def human(r: dict[str, Any]) -> str:
        if r["identical"]:
            return "%s and %s are identical." % (r["from"], r["to"])
        head = "%s -> %s  (+%d/-%d)" % (r["from"], r["to"], r["stats"]["added_lines"], r["stats"]["removed_lines"])
        return head + "\n" + r["patch"].rstrip("\n")
    emit(ctx, res, human)


@app.command("bump")
@guarded
def bump_cmd(ctx: typer.Context, name: str, part: str = typer.Option("patch", "--part", help="major|minor|patch"),
             message: str = typer.Option("", "--message", "-m")) -> None:
    """Copy the latest version of a skill as a new version."""
    res = ctx.obj.hub.bump(name, part, message)
    emit(ctx, res, lambda r: "bumped %s %s -> %s" % (r["added"][0]["name"], r["added"][0]["previous"],
                                                   r["added"][0]["version"]))


@app.command("remove")
@guarded
def remove_cmd(ctx: typer.Context, spec: str = typer.Argument(..., help="name (all versions) or name@version")) -> None:
    """Remove a skill or one version from the library."""
    res = ctx.obj.hub.remove(spec)
    emit(ctx, res, lambda r: "removed %s %s" % (r["name"], ", ".join(r["removed"])))


# --- conversion ----------------------------------------------------------------------------

@app.command("formats")
@guarded
def formats_cmd(ctx: typer.Context) -> None:
    """List supported import/export formats."""
    res = ctx.obj.hub.formats()
    emit(ctx, res, lambda r: "\n".join("%-10s %-32s %s%s" % (f["key"], f["label"], f["target"],
                                                             "" if f["on_demand"] else "  (always on)")
                                       for f in r["formats"]))


@app.command("convert")
@guarded
def convert_cmd(ctx: typer.Context, source: str = typer.Argument(..., help="Registry name[@version] or a path."),
                to: str = typer.Option(..., "--to", "-t", help="Target format (see 'formats')."),
                from_fmt: str = typer.Option(None, "--from", "-f", help="Source format if a path."),
                out: Path = typer.Option(None, "--out", "-o", help="Write files here (default: print main file)."),
                name: str = typer.Option(None, "--name", help="Pick one skill from a multi-skill source.")) -> None:
    """Convert a skill to another agent's format, with lossy-field warnings."""
    res = ctx.obj.hub.convert(source, to, from_fmt, out, name)

    def human(r: dict[str, Any]) -> str:
        lines = []
        if r["written"]:
            lines.append("wrote %d file(s) for %s:" % (len(r["written"]), r["label"]))
            lines += ["  " + p for p in r["written"]]
        else:
            lines.append("# %s  (%s)" % (r["main"], r["label"]))
            lines.append(r["files"][r["main"]].get("text", "(binary)").rstrip("\n"))
            if len(r["files"]) > 1:
                lines.append("# + %d more file(s); pass --out to write them" % (len(r["files"]) - 1))
        for warn in r["warnings"]:
            lines.append("warning: " + warn)
        lines.append("round-trip: %s" % ("lossless" if r["roundtrip_ok"] else "lossy (%s)" % ", ".join(r["lossy_fields"])))
        return "\n".join(lines)
    emit(ctx, res, human)


@app.command("lint")
@guarded
def lint_cmd(ctx: typer.Context, source: str = typer.Argument(..., help="Skill folder, file or registry name."),
             strict: bool = typer.Option(False, "--strict", help="Fail on warnings too.")) -> None:
    """Validate frontmatter, description quality, file references and script permissions."""
    res = ctx.obj.hub.lint(source)

    def human(r: dict[str, Any]) -> str:
        if not r["issues"]:
            return "%s: no issues" % r["skill"]
        lines = ["%s: %d error(s), %d warning(s)" % (r["skill"] or source, r["errors"], r["warnings"])]
        for i in r["issues"]:
            lines.append("  %s %-7s %s" % (i["code"], i["severity"], i["message"]) + (" -> %s" % i["hint"] if i["hint"] else ""))
        if r["suggested_description"]:
            lines.append("suggested description:\n  " + r["suggested_description"])
        return "\n".join(lines)
    emit(ctx, res, human)
    if res["errors"] or (strict and res["warnings"]):
        raise typer.Exit(1)


# --- install / pin ------------------------------------------------------------------------------

@app.command("install")
@guarded
def install_cmd(ctx: typer.Context, spec: str = typer.Argument(None, help="name[@version]; omit with --from-lock"),
                target: Path = typer.Option(Path("."), "--target", "-d", help="Folder to install into."),
                to: str = typer.Option("claude", "--to", "-t", help="Format to install as."),
                from_lock: bool = typer.Option(False, "--from-lock", help="Install everything in skillab.lock.json.")) -> None:
    """Install a skill version into a folder (any format) and record it in skillab.lock.json."""
    if from_lock or not spec:
        res = ctx.obj.hub.install_locked(target)
        emit(ctx, res, lambda r: "\n".join("installed %s@%s (%s)" % (i["name"], i["version"], i["format"])
                                           for i in r["installed"]))
        return
    res = ctx.obj.hub.install(spec, target, to)

    def human(r: dict[str, Any]) -> str:
        lines = ["installed %s@%s as %s into %s%s" % (r["name"], r["version"], r["format"], r["target"],
                                                     " (pinned)" if r["pinned"] else "")]
        lines += ["  " + p for p in r["written"]]
        lines += ["warning: " + w for w in r["warnings"]]
        return "\n".join(lines)
    emit(ctx, res, human)


@app.command("pin")
@guarded
def pin_cmd(ctx: typer.Context, spec: str, target: Path = typer.Option(Path("."), "--target", "-d"),
            to: str = typer.Option("claude", "--to", "-t")) -> None:
    """Pin name@version in a folder's skillab.lock.json (later installs stay on it)."""
    res = ctx.obj.hub.pin(spec, target, to)
    emit(ctx, res, lambda r: "pinned %s@%s (%s) in %s" % (r["name"], r["version"], r["format"], r["lock"]))


# --- authoring wizard ----------------------------------------------------------------------------

def choose(question: str, options: list[str], default: int = 1, allow_free: bool = True) -> str:
    """Numbered choice; free text is accepted when allow_free is set."""
    typer.echo(question)
    for i, option in enumerate(options, 1):
        typer.echo("  %d) %s" % (i, option))
    hint = "number" + (" or type your own" if allow_free else "")
    while True:
        answer = str(typer.prompt("Choose (%s)" % hint, default=str(default))).strip()
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        if allow_free and answer and not answer.isdigit():
            return answer
        typer.echo("Please pick 1-%d%s." % (len(options), " or type text" if allow_free else ""))


@app.command("new")
@guarded
def new_cmd(ctx: typer.Context, name: str = typer.Option(None, "--name"),
            description: str = typer.Option(None, "--description"),
            tags: str = typer.Option(None, "--tags", help="Comma-separated."),
            resources: str = typer.Option(None, "--resources", help="scripts,references or none"),
            out: Path = typer.Option(Path("."), "--out", "-o", help="Parent folder for the new skill."),
            yes: bool = typer.Option(False, "--yes", "-y", help="No questions; use defaults.")) -> None:
    """Wizard: create a new skill folder (numbered choices, or type your own)."""
    if not name:
        name = "my-skill" if yes else str(typer.prompt("Skill name (lowercase-with-hyphens)"))
    name = slugify(name)
    words = name.replace("-", " ")
    if not description:
        purpose = words if yes else str(typer.prompt("In a few words, what should it do?", default=words))
        purpose = purpose.strip().rstrip(".")
        cap = purpose[0].upper() + purpose[1:]
        options = [
            "%s. Use when the user asks to %s." % (cap, purpose[0].lower() + purpose[1:]),
            "%s. Use whenever the user mentions %s." % (cap, words),
            suggest_description(Skill(name=name, description=purpose)),
        ]
        description = options[0] if yes else choose("Pick a description:", options)
    if tags is None:
        guess = [w for w in name.split("-") if len(w) > 2][:3]
        if yes:
            tags = ",".join(guess)
        else:
            picked = choose("Tags:", [", ".join(guess) or "none", "none"])
            tags = "" if picked == "none" else picked
    tag_list = [t.strip() for t in tags.split(",") if t.strip() and t.strip() != "none"]
    if resources is None:
        if yes:
            resources = "none"
        else:
            options = ["scripts/ (with a starter script)", "references/ (docs read on demand)", "both", "none"]
            picked = choose("Bundle resources?", options, default=4, allow_free=False)
            resources = {options[0]: "scripts", options[1]: "references", options[2]: "scripts,references"}.get(picked, "none")
    res_list = [r.strip() for r in resources.split(",") if r.strip() in ("scripts", "references")]
    res = ctx.obj.hub.new_skill(name, description, tag_list, res_list, out)

    def human(r: dict[str, Any]) -> str:
        lines = ["created %s" % r["path"]]
        lines += ["  lint %s %s: %s" % (i["code"], i["severity"], i["message"]) for i in r["lint"]]
        return "\n".join(lines)
    emit(ctx, res, human)


# --- servers / site / chat -------------------------------------------------------------------------

@app.command("build-site")
@guarded
def build_site_cmd(ctx: typer.Context, out: Path = typer.Option(Path("dist/site"), "--out", "-o"),
                   examples: Path = typer.Option(None, "--examples", help="Build from this folder of skills "
                                                                         "instead of the library."),
                   title: str = typer.Option("SkilLab hub", "--title")) -> None:
    """Generate the static PWA (browse, search, export preview, diff)."""
    from .site import build_examples_site, build_site

    res = build_examples_site(examples, out, title) if examples else build_site(ctx.obj.hub, out, title)
    emit(ctx, res, lambda r: "built %s: %d skills" % (r["out"], r["skills"]))


@app.command("serve")
def serve_cmd(ctx: typer.Context, host: str = typer.Option("127.0.0.1", "--host"),
              port: int = typer.Option(8765, "--port"),
              token: str = typer.Option(None, "--token", envvar="SKILLAB_HUB_TOKEN", help="Require a bearer token."),
              cors: bool = typer.Option(False, "--cors", help="Allow browser pages on other origins.")) -> None:
    """Run the local HTTP/JSON API (+ /openapi.json and the MCP streamable-HTTP endpoint at /mcp)."""
    from .api import make_server

    if host not in ("127.0.0.1", "localhost", "::1") and not token:
        typer.echo("warning: listening on %s without --token; anyone on the network can use it." % host, err=True)
    server = make_server(ctx.obj.hub, host, port, token, cors)
    typer.echo("skillab-hub API on http://%s:%d  (OpenAPI: /openapi.json, MCP: /mcp). Ctrl+C to stop."
               % (host, server.server_address[1]))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


@app.command("mcp")
def mcp_cmd(ctx: typer.Context, http: int = typer.Option(None, "--http", help="Serve streamable HTTP on this port "
                                                                               "instead of stdio.")) -> None:
    """Run the MCP server (stdio by default)."""
    if http:
        serve_cmd(ctx, port=http, host="127.0.0.1", token=None, cors=False)
        return
    from .mcp_server import serve

    serve(ctx.obj.hub)


@app.command("openapi")
def openapi_cmd(out: Path = typer.Option(None, "--out", "-o"),
                url: str = typer.Option("http://127.0.0.1:8765", "--url")) -> None:
    """Print or write the OpenAPI spec of the HTTP API."""
    from .api import openapi_spec

    text = json.dumps(openapi_spec(url), indent=2) + "\n"
    if out:
        out.write_text(text, encoding="utf-8", newline="\n")
        typer.echo("wrote %s" % out)
    else:
        typer.echo(text, nl=False)


@app.command("chat")
def chat_cmd(ctx: typer.Context, message: list[str] = typer.Argument(None, help="One-shot message; omit for a session."),
             no_llm: bool = typer.Option(False, "--no-llm", help="Rules only, even if an LLM is configured.")) -> None:
    """Talk to the hub in plain language ('find me a skill for PDFs', 'convert this to cursor rules')."""
    from .chat import ChatSession

    session = ChatSession(ctx.obj.hub, llm=False if no_llm else None)

    def show(res: dict[str, Any]) -> None:
        if ctx.obj.json:
            typer.echo(json.dumps(res, indent=2, ensure_ascii=False, default=str))
            return
        typer.echo(res["reply"])
        _print_suggestions(res["suggestions"])

    if message:
        show(session.ask(" ".join(message)))
        return
    show(session.greeting())
    while True:
        try:
            line = input("\nyou> ")
        except (EOFError, KeyboardInterrupt):
            typer.echo("")
            break
        res = session.ask(line)
        show(res)
        if res["intent"] and res["intent"]["action"] == "quit":
            break


@app.command("style-twin-draft")
def style_twin_draft_cmd(ctx: typer.Context,
                         request: Path = typer.Option(None, "--request", "-r",
                                                      help="JSON from the Router dashboard step: selected_skills, "
                                                           "skill_tiers, style_profile, delay_ms, optional name. "
                                                           "Omit to use sample data."),
                         out: Path = typer.Option(Path("styletwin-drafts"), "--out", "-o", help="Local output directory."),
                         name: str = typer.Option(None, "--name", help="Custom skill name."),
                         delay_ms: float = typer.Option(None, "--delay-ms", help="P-Delay value in ms; wins over the request's."),
                         settings: list[str] = typer.Option(None, "--balance", help="Override a Balance setting, "
                                                            "name=value (repeatable).")) -> None:
    """Style-twin custom package flow (skeleton): write a LOCAL draft skill (SKILL.md + skill.yaml). Never publishes.

    Refuses when Balance finds the tier mix too far off, or when no delay is set."""
    from .balance import parse_settings
    from .styletwin_package import SAMPLE_REQUEST, build_draft

    req = json.loads(request.read_text(encoding="utf-8")) if request else SAMPLE_REQUEST
    try:
        res = build_draft(out, list(req.get("selected_skills") or []), dict(req.get("style_profile") or {}),
                          name or req.get("name") or "my-style-twin",
                          delay_ms=req.get("delay_ms") if delay_ms is None else delay_ms,
                          skill_tiers=req.get("skill_tiers"), proficiency_vector=req.get("proficiency_vector"),
                          balance_overrides={**(req.get("balance_overrides") or {}), **parse_settings(settings)})
    except ValueError as exc:
        typer.echo(f"error: {exc}")
        raise typer.Exit(2) from exc
    emit(ctx, res, lambda r: "Draft written to %s\n  %s\n%s" % (r["draft_dir"], "\n  ".join(r["files"]), r["note"]))


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    app()


if __name__ == "__main__":
    main()
