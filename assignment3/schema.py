"""The outline schema: the contract between the agent and the builder."""

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Names as in the table on page 1 of the assignment
LEVELS = {1: "אבני בניין", 2: "תזמור", 3: "סוכן", 4: "מסגרת עבודה לסוכן"}

Kind = Literal["title", "objectives", "architecture", "concept", "code", "limits",
               "comparison", "process", "summary", "sources"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Layer(Strict):
    name: str
    api: str
    role: str


class Table(Strict):
    headers: list[str]
    rows: list[list[str]]


class Branch(Strict):
    """A fork after the last station in steps. The first option is drawn on top, the second below it."""

    options: list[str] = Field(min_length=2, max_length=2)
    labels: list[str] = Field(min_length=2, max_length=2, description="The condition that leads to each option")
    back_to: str | None = Field(default=None, description="A station in steps that the second option returns to")
    then: str | None = Field(default=None, description="A station that both options lead to")


class Slide(Strict):
    """One slide. checks.py verifies which fields each kind needs."""

    id: str = Field(pattern=r"^s\d{2}$")
    title: str
    level: int = Field(ge=0, le=4, description="1-4 for a level slide, 0 otherwise")
    kind: Kind
    notes: str = Field(description="Hebrew speaker notes")
    sources: list[str] = Field(description="Source ids from sources.json")

    bullets: list[str] = []
    steps: list[str] = []
    branch: Branch | None = None
    api: str | None = None
    layers: list[Layer] = []
    table: Table | None = None

    code: str | None = None
    code_origin: Literal["source", "adapted", "new"] | None = None
    depends_on: list[str] = Field(default=[], description="Ids of earlier code slides this code continues")
    runs_locally: bool = False
    code_input: str | None = None
    expected_output: str | None = None
    output_kind: Literal["measured", "illustrative"] | None = None

    expected: str | None = None
    limitation: str | None = None
    use_case: str | None = None
    developer_duty: str | None = None


class Outline(Strict):
    skill_version: str
    slides: list[Slide]

    def by_id(self) -> dict[str, Slide]:
        return {s.id: s for s in self.slides}


class Issue(BaseModel):
    """One problem found by a check."""

    code: str
    slide: str | None = None
    message: str


def load_outline(path: Path) -> Outline:
    return Outline.model_validate_json(Path(path).read_text(encoding="utf-8"))


def save_outline(outline: Outline, path: Path) -> None:
    data = outline.model_dump(exclude_defaults=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def load_sources(workspace: Path) -> dict[str, dict]:
    items = json.loads((workspace / "sources.json").read_text(encoding="utf-8"))
    return {s["id"]: s for s in items}


# Direction marks the builder adds around English inside Hebrew. Removed before comparing texts.
BIDI_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def plain(text: str) -> str:
    """The text as a reader sees it: no backticks and no direction marks."""
    return BIDI_MARKS.sub("", text).replace("`", "").replace("\u2011", "-").replace("\x0b", "\n").strip()
