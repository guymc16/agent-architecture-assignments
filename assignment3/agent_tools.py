"""The tools the agent gets, and the state of one run. The limits hold even if the model ignores its instructions."""

import json
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path

from langchain_core.tools import tool
from pydantic import ValidationError

import config
from builder import build_presentation
from checks import check_deck, check_outline
from paths import PathError, check_output_name, resolve_inside
from schema import Issue, Outline, Slide, load_outline, load_sources, save_outline


@dataclass
class RunState:
    """State of one run. Only pipeline.py advances round_number."""

    run_id: str
    workspace: Path = config.WORKSPACE
    round_number: int = 0
    validations: int = 0
    build: dict | None = None               # build_deck result of the current round
    sources: dict = field(default_factory=dict)
    brief: dict = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)    # the agent may call several tools at once

    def __post_init__(self):
        self.sources = load_sources(self.workspace)
        self.brief = json.loads((self.workspace / "brief.json").read_text(encoding="utf-8"))
        self.run_dir.mkdir(parents=True, exist_ok=False)

    @property
    def run_dir(self) -> Path:
        return self.workspace / "runs" / self.run_id

    @property
    def round_dir(self) -> Path:
        return self.run_dir / f"round_{self.round_number}"

    @property
    def outline_path(self) -> Path:
        return self.run_dir / "outline.json"

    @property
    def virtual_outline(self) -> str:
        return f"/runs/{self.run_id}/outline.json"

    def start_round(self, number: int):
        self.round_number, self.validations, self.build = number, 0, None


def issue_dicts(issues: list[Issue]) -> list[dict]:
    return [i.model_dump(exclude_none=True) for i in issues]


def failed(code: str, message: str) -> dict:
    return {"status": "failed", "path": None, "slide_count": 0, "checks": [{"code": code, "message": message}]}


def build_from_spec(spec_path: str, output_name: str, workspace: Path, target_dir: Path,
                    sources: dict, brief: dict) -> dict:
    """The build itself, without an agent: check paths, check the spec, build, reopen and check.

    Used by the build_deck tool and by build_local.py.
    """
    try:
        spec = resolve_inside(workspace, spec_path)
        name = check_output_name(output_name)
        target = target_dir.resolve() / name
        if target.parent != target_dir.resolve() or not target.is_relative_to(workspace.resolve()):
            raise PathError("יעד הפלט מחוץ לתיקיית העבודה")
    except PathError as error:
        return failed("path_rejected", str(error))
    try:
        outline = load_outline(spec)
    except FileNotFoundError:
        return failed("spec_missing", f"אין קובץ {spec_path}")
    except ValidationError as error:
        return failed("schema", str(error)[:1500])
    issues = check_outline(outline, sources)
    if issues:
        return {"status": "failed", "path": None, "slide_count": 0, "checks": issue_dicts(issues)}
    try:
        build_presentation(outline, sources, brief, target)
    except FileExistsError as error:
        return failed("file_exists", str(error))
    shutil.copyfile(spec, target_dir / "outline.json")      # the spec this deck was built from
    issues = check_deck(target, outline, sources, brief)
    return {"status": "failed" if issues else "passed",
            "path": "/" + target.relative_to(workspace.resolve()).as_posix(),
            "slide_count": len(outline.slides), "checks": issue_dicts(issues)}


def make_tools(state: RunState) -> list:
    @tool
    def save_slides(slides: list[Slide], skill_version: str) -> dict:
        """Add slides to the outline of the current run, or replace slides that have the same id.

        Slides are kept sorted by id. Returns the outline path and the ids saved so far.
        skill_version is the version written at the top of the skill file you followed.
        """
        path = state.outline_path
        with state.lock:
            by_id = load_outline(path).by_id() if path.exists() else {}
            by_id |= {s.id: s for s in slides}
            save_outline(Outline(skill_version=skill_version, slides=[by_id[k] for k in sorted(by_id)]), path)
        return {"spec_path": state.virtual_outline, "saved_now": [s.id for s in slides], "all_ids": sorted(by_id)}

    @tool
    def validate_outline(spec_path: str) -> dict:
        """Check an outline before building: coverage, fields, notes, sources and code. Runs the local examples."""
        if state.validations >= config.MAX_VALIDATIONS:
            return failed("validation_limit", "נוצלו כל בדיקות ה-outline בסבב הזה. סיימו וכתבו מה נשאר")
        state.validations += 1
        try:
            outline = load_outline(resolve_inside(state.workspace, spec_path))
        except (PathError, FileNotFoundError, ValidationError) as error:
            return failed("spec_unreadable", str(error)[:1500])
        issues = check_outline(outline, state.sources)
        return {"status": "failed" if issues else "passed", "slide_count": len(outline.slides),
                "validations_left": config.MAX_VALIDATIONS - state.validations, "checks": issue_dicts(issues)}

    @tool
    def build_deck(spec_path: str, output_name: str) -> dict:
        """Build one complete deck from a validated JSON spec, then reopen the file and check it.

        output_name is a bare file name such as deck.pptx. Allowed once per round.
        """
        if state.build is not None:
            return failed("already_built", "כבר נבנתה מצגת בסבב הזה. סיימו והמתינו לדוח")
        result = build_from_spec(spec_path, output_name, state.workspace, state.round_dir, state.sources, state.brief)
        if result["path"]:          # a refusal before building does not use up the build of this round
            state.build = result
        return result

    return [save_slides, validate_outline, build_deck]
