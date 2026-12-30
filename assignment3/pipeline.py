"""The agent and the control loop: brief, outline, validation, build_deck, file checks, up to two repairs.

The agent writes content and calls tools. Python counts the rounds, checks the result itself after each one
and decides whether to go on. Only the last round sets the status:
passed        the deterministic checks passed, the review was completed and left no must_fix comment
needs_review  the file is valid, but a must_fix comment is open, the review did not finish, or the agent crashed
failed        the last round did not pass. An earlier good round is listed in last_passing_round, not as success
"""

import hashlib
import json
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

from deepagents import FilesystemPermission, create_deep_agent
from deepagents.backends import FilesystemBackend
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware, hook_config
from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, Field

import config
import render
from agent_tools import RunState, issue_dicts, make_tools
from checks import check_deck, check_outline
from paths import resolve_inside
from schema import Issue, Outline, load_outline, plain

# Short on purpose. The deck structure, the style and the tool contract are written only in the skill.
SYSTEM_PROMPT = """You prepare Hebrew teaching presentations from a brief.
Before writing anything, find the skill that fits the task, read all of it and its reference files, and follow it.
Do the work yourself with your tools; do not delegate it.
Report the real status returned by the tools. Never claim success that a tool did not report."""

FIRST_MESSAGE = """Create the complete presentation described in /brief.json.
The output name is deck.pptx. Finish when the deck of this round was built, or when a limit was reached."""

REPAIR_MESSAGE = """Repair round {n} of {max}. The deck of the previous round has the problems below.
Fix the listed slides, validate again, and build again with output name deck.pptx.

{report}"""

FEEDBACK_MESSAGE = """The deck in {spec} passed all checks. It was then reviewed, and these are the comments.
Fix only the slides in the comments, keep the other slides as they are, validate, and build with output name deck.pptx.

{comments}"""


# ---------- trace ----------

class Trace(AgentMiddleware):
    """Write every model call and tool call to trace.jsonl, without keys and without full local paths."""

    def __init__(self, state: RunState):
        super().__init__()
        self.state, self.path = state, state.run_dir / "trace.jsonl"
        self.lock = threading.Lock()            # tool calls of one model turn run in parallel threads
        self.model_calls = 0
        self.deadline = float("inf")
        self.tokens = {"input": 0, "output": 0}
        self.unverified: list[dict] = []        # comments of the last review whose quotes were not found

    def write(self, event: str, **data):
        row = {"time": datetime.now().isoformat(timespec="seconds"), "round": self.state.round_number,
               "event": event, **data}
        with self.lock, self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def out_of_time(self) -> bool:
        return time.time() > self.deadline

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime):
        """The time limit is checked before every model call. A call that already started is allowed to finish."""
        if self.out_of_time():
            self.write("time_limit", minutes=config.MAX_MINUTES)
            return {"jump_to": "end", "messages": [AIMessage("Stopped: time limit reached.")]}

    def wrap_model_call(self, request, handler):
        start = time.time()
        response = handler(request)
        self.model_calls += 1
        message = response.result[-1]
        usage = message.usage_metadata or {}
        self.tokens["input"] += usage.get("input_tokens", 0)
        self.tokens["output"] += usage.get("output_tokens", 0)
        self.write("model", call=self.model_calls, seconds=round(time.time() - start, 1),
                   tokens_in=usage.get("input_tokens"), tokens_out=usage.get("output_tokens"),
                   requested_tools=[c["name"] for c in message.tool_calls])
        return response

    def wrap_tool_call(self, request, handler):
        call, start = request.tool_call, time.time()
        result = handler(request)
        text = getattr(result, "text", None) or str(getattr(result, "content", "")) or "(state update)"
        row = {"tool": call["name"], "tool_call_id": call["id"], "args": self._args(call),
               "seconds": round(time.time() - start, 1), "ok": getattr(result, "status", "success") != "error",
               "result": text[:700]}
        if call["name"] == "read_file":
            row |= {"result": text[:160], "result_chars": len(text)}
            if str(call["args"].get("file_path", "")).endswith("SKILL.md"):
                row |= self._skill_proof(str(call["args"]["file_path"]), text)
        self.write("tool", **row)
        return result

    def _skill_proof(self, virtual: str, returned: str) -> dict:
        """Compare what the agent received with the file itself, so a partial read is not logged as a full one."""
        file = resolve_inside(self.state.workspace, virtual)
        if not file.is_file():
            return {"skill_fully_returned": False}
        content = file.read_text(encoding="utf-8")
        version = re.search(r'version: "(.+?)"', returned)
        return {"skill_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "skill_version_returned": version.group(1) if version else None,
                "skill_fully_returned": all(line.strip() in returned for line in content.splitlines())}

    @staticmethod
    def _args(call) -> dict:
        args = call["args"]
        if call["name"] == "save_slides":
            return {"skill_version": args.get("skill_version"), "slides": [
                f"{s.get('id')} {s.get('kind')}: {s.get('title')}" for s in args.get("slides", []) if isinstance(s, dict)]}
        return {k: v if len(str(v)) < 300 else str(v)[:300] + "..." for k, v in args.items()}


# ---------- the agent ----------

def make_agent(state: RunState, trace: Trace):
    """One Deep Agent. No part of the work gains from a separate context, so there is no sub-agent."""
    return create_deep_agent(
        model=ChatOpenAI(model=config.MODEL_NAME, timeout=config.REQUEST_TIMEOUT, max_retries=2),
        tools=make_tools(state),
        system_prompt=SYSTEM_PROMPT,
        skills=["/skills/"],
        backend=FilesystemBackend(root_dir=state.workspace, virtual_mode=True),
        # The built-in file tools are read-only. Writing goes through save_slides and build_deck, which check paths.
        permissions=[FilesystemPermission(operations=["write"], paths=["/**"], mode="deny")],
        middleware=[trace, ModelCallLimitMiddleware(run_limit=config.MODEL_CALLS_PER_ROUND,
                                                    thread_limit=config.MODEL_CALLS_TOTAL, exit_behavior="end")],
        checkpointer=InMemorySaver(),
    )


# ---------- model feedback, separate from the checks ----------

class ReviewItem(BaseModel):
    slide: str = Field(description="The slide id, for example s05. Not the title")
    slide_quote: str = Field(description="The wrong words, copied exactly from the slide's content or code")
    notes_quote: str = Field(description="The words in the source notes that contradict them, copied exactly. Empty for a language problem")
    severity: Literal["must_fix", "suggestion"]
    problem: str = Field(description="What is wrong, in Hebrew, one sentence")
    fix: str = Field(description="Concrete fix, in Hebrew, one sentence")


class Review(BaseModel):
    items: list[ReviewItem]


REVIEW_PROMPT = """You review the text of a Hebrew course deck against the source notes below.
Go over the slides one by one. For each: does the title say something true in natural Hebrew? Do the bullets
describe what the code really does? Are names in the code misleading?
Report must_fix only for a technical claim that contradicts the notes, code whose explanation is wrong,
or a Hebrew title or sentence that is broken, ungrammatical or says something other than what was meant. Style preferences are suggestions. At most 6 items.
Before reporting, check that the two quotes really disagree. An empty list is a good answer. Output format, layout and file validity are checked elsewhere.

SOURCE NOTES
{notes}

DECK
{deck}"""


def _flat(text: str) -> str:
    """For comparing quotes: no spaces, quotation marks or slashes."""
    return re.sub(r"""[\s"'`\\]+|\\n""", "", text.replace("\\n", " "))


# Connecting words a reviewer may add before a quote. No negation here: it would reverse the meaning.
LEAD_IN = re.compile(r"^(?:יש|גם|וגם|לכן|כי)\s+")
MIN_NOTES_QUOTE = 8        # characters without spaces. A shorter quote from the notes is found almost anywhere


def find_quote(quote: str, text: str) -> list[tuple[int, int]]:
    """Where each part of the quote stands in the flat text. An empty list means that it is not there.

    A reviewer may shorten a quote with three dots, join whole notes that are not neighbours, end it with a period,
    or add one connecting word before it. Every part must appear word for word, and in the same order.
    """
    quote = re.sub(r"^\s*[-*]\s+", "", quote.strip().strip("\"'`"))
    for version in (quote, LEAD_IN.sub("", quote)):
        parts = [_flat(p).strip(".,;:") for p in re.split(r"\.{3}|\u2026|\n\s*[-*]\s+", version)]
        places, position = [], 0
        for part in filter(None, parts):
            start = text.find(part, position)
            if start < 0:
                places = []
                break
            position = start + len(part)
            places.append((start, position))
        if places:
            return places
    return []


class SourceNotes:
    """The source notes as flat text without the [source-id] marks, plus the line and the ids of each part.

    A quote of two neighbouring notes is found even though a mark stands between them, and stays traceable.
    Only brackets that hold known source ids are removed, so tools=[course_lookup] stays part of the text.
    """

    def __init__(self, notes: str, source_ids):
        self.source_ids, self.text, self.lines = set(source_ids), "", []
        for number, line in enumerate(notes.splitlines(), 1):
            clean, ids = self._split_marks(line)
            start = len(self.text)
            self.text += _flat(re.sub(r"^\s*[-*]\s+", "", clean))
            self.lines.append((start, len(self.text), number, ids))

    def _split_marks(self, text: str) -> tuple[str, list[str]]:
        ids: list[str] = []

        def take(mark):
            found = [part.strip() for part in mark.group(1).split(",")]
            if not self.source_ids.issuperset(found):
                return mark.group()
            ids.extend(found)
            return ""
        return re.sub(r"\[([^\[\]]+)\]", take, text), ids

    def trace(self, quote: str) -> dict | None:
        """The lines and source ids behind a quote, or None if the notes do not contain it."""
        places = find_quote(self._split_marks(quote)[0], self.text)
        if sum(end - start for start, end in places) < MIN_NOTES_QUOTE:
            return None
        touched = [(n, ids) for start, end, n, ids in self.lines if any(start < b and end > a for a, b in places)]
        return {"lines": [n for n, _ in touched], "sources": sorted({i for _, ids in touched for i in ids})}


def slide_text(slide) -> str:
    """The slide as the reviewer saw it, and again as plain values, for a quote that joins two fields."""
    data = slide.model_dump()

    def values(node):
        if isinstance(node, dict):
            node = list(node.values())
        return [v for item in node for v in values(item)] if isinstance(node, list) else [str(node)]

    return _flat(json.dumps(data, ensure_ascii=False)) + "\n" + _flat(" ".join(values(data)))


def review_outline(outline: Outline, state: RunState, trace: Trace) -> Review:
    notes = (state.workspace / "source_notes.md").read_text(encoding="utf-8")
    deck = json.dumps(outline.model_dump(exclude_defaults=True)["slides"], ensure_ascii=False)
    llm = ChatOpenAI(model=config.REVIEW_MODEL_NAME, timeout=config.REQUEST_TIMEOUT, max_retries=2)
    review = llm.with_structured_output(Review).invoke(REVIEW_PROMPT.format(notes=notes, deck=deck))
    # A comment without a real quote from the slide, or with an invented quote from the notes, starts no repair.
    # It is still listed in the summary: the quote may be wrong while the comment itself is right.
    slides, source_notes = {s.id: slide_text(s) for s in outline.slides}, SourceNotes(notes, state.sources)
    verified, trace.unverified, evidence = [], [], []
    for item in review.items:
        support = source_notes.trace(item.notes_quote) if item.notes_quote.strip() else {"language_only": True}
        if item.slide in slides and find_quote(item.slide_quote, slides[item.slide]) and support:
            verified.append(item)
            evidence.append({"slide": item.slide, **support})
        else:
            trace.unverified.append(item.model_dump())
    review.items = verified
    trace.write("review", model=config.REVIEW_MODEL_NAME, items=len(verified), evidence=evidence, unverified=trace.unverified,
                must_fix=sum(i.severity == "must_fix" for i in review.items))
    return review


# ---------- control loop ----------

def changed_slides(before: Outline | None, after: Outline) -> dict[str, list[str]]:
    """Which fields changed in each slide between two rounds."""
    if before is None:
        return {}
    old, out = before.by_id(), {}
    for s in after.slides:
        if s.id not in old:
            out[s.id] = ["new"]
        elif s != old[s.id]:
            out[s.id] = [f for f in type(s).model_fields if getattr(s, f) != getattr(old[s.id], f)]
    return out


def verify(state: RunState, use_powerpoint: bool) -> tuple[list[Issue], str]:
    """Check the result again from disk, without trusting what the agent or the tool reported."""
    if state.build is None:
        return [Issue(code="no_deck", message="הסבב הסתיים בלי מצגת. מתקנים את ה-outline ובונים")], "skipped"
    deck, spec = state.round_dir / Path(state.build["path"]).name, state.round_dir / "outline.json"
    outline = load_outline(spec)
    issues = check_outline(outline, state.sources) + check_deck(deck, outline, state.sources, state.brief)
    if not use_powerpoint:
        return issues, "skipped"
    measured = render.render(deck, state.round_dir / "deck.pdf", state.round_dir / "slides")
    return issues + measured, "done"


def run_pipeline(run_id: str | None = None, use_powerpoint: bool | None = None, review: bool = True,
                 base_run: str | None = None, comments: str = "") -> dict:
    """A full run from the brief. With base_run and comments the agent repairs an existing run, under the same limits."""
    state = RunState(run_id or datetime.now().strftime("run_%Y%m%d_%H%M%S"))
    trace = Trace(state)
    agent = make_agent(state, trace)
    use_powerpoint = render.available() if use_powerpoint is None else use_powerpoint
    start, rounds, previous, best = time.time(), [], None, None
    trace.deadline = start + config.MAX_MINUTES * 60
    message, review_calls, stop = FIRST_MESSAGE, 0, "repair_limit"
    comments_left: list[ReviewItem] = []        # must_fix comments not yet confirmed as fixed
    reviewed = None                             # whether the last round was reviewed
    if base_run:
        base = config.RUNS / base_run
        done = json.loads((base / "summary.json").read_text(encoding="utf-8"))
        if done["final_round"] is None:
            raise ValueError(f"{base_run} לא הסתיימה במצגת תקינה")
        shutil.copyfile(base / f"round_{done['final_round']}" / "outline.json", state.outline_path)
        previous = load_outline(state.outline_path)
        message = FEEDBACK_MESSAGE.format(spec=state.virtual_outline, comments=comments)
        trace.write("comments", base_run=base_run, comments=comments)
    trace.write("start", model=config.MODEL_NAME, limits={
        "repair_rounds": config.MAX_REPAIR_ROUNDS, "model_calls_per_round": config.MODEL_CALLS_PER_ROUND,
        "model_calls_total": config.MODEL_CALLS_TOTAL, "minutes": config.MAX_MINUTES})

    for number in range(config.MAX_REPAIR_ROUNDS + 1):
        if trace.out_of_time() or trace.model_calls >= config.MODEL_CALLS_TOTAL:
            stop = "time_or_call_limit"
            break
        state.start_round(number)
        error = None
        try:
            agent.invoke({"messages": [("user", message)]},
                         {"configurable": {"thread_id": state.run_id}, "recursion_limit": 200})
        except Exception as exc:        # network or model error: record it, never report success
            error = f"{type(exc).__name__}: {str(exc)[:300]}"
        issues, rendering = verify(state, use_powerpoint)
        report = {"round": number, "built": state.build is not None, "agent_error": error,
                  "deterministic": {"passed": not issues, "issues": issue_dicts(issues), "powerpoint": rendering},
                  "changed_since_previous": {}, "model_feedback": None}
        reviewed = None
        if state.build:
            outline = load_outline(state.round_dir / "outline.json")
            report["changed_since_previous"] = changed_slides(previous, outline)
            previous = outline
            if not issues:
                best = number
                if review and trace.out_of_time():
                    reviewed, report["model_feedback"] = False, "review skipped: time limit"
                elif review:        # also in the last round, to confirm that the earlier comment was fixed
                    review_calls += 1
                    try:
                        items = review_outline(outline, state, trace).items
                        comments_left = [i for i in items if i.severity == "must_fix"]
                        reviewed, report["model_feedback"] = True, [i.model_dump() for i in items]
                    except Exception as exc:        # without a new review the earlier comments stay open
                        reviewed, report["model_feedback"] = False, f"review failed: {type(exc).__name__}"
        state.round_dir.mkdir(exist_ok=True)
        (state.round_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        trace.write("round_end", built=report["built"], passed=not issues, issues=len(issues), must_fix=len(comments_left))
        rounds.append(report)
        if error and not state.build:
            stop = "agent_error"
            break
        if not issues and not comments_left:
            # Another repair round cannot fix a missing review, so stop here either way
            stop = "review_not_completed" if reviewed is False else "agent_error" if error else "all_checks_passed"
            break
        lines = [f"- [{i.code}] {i.slide or 'deck'}: {i.message}" for i in issues]
        lines += [f"- [reviewer comment, judge it against the source notes] {i.slide}: {i.problem} {i.fix}" for i in comments_left]
        message = REPAIR_MESSAGE.format(n=number + 1, max=config.MAX_REPAIR_ROUNDS, report="\n".join(lines))

    if stop == "repair_limit" and (trace.out_of_time() or trace.model_calls >= config.MODEL_CALLS_TOTAL):
        stop = "time_or_call_limit"
    not_started = {"code": "no_deck", "message": "הריצה נעצרה לפני הסבב הראשון"}
    last_issues = rounds[-1]["deterministic"]["issues"] if rounds else [not_started]
    open_issues = last_issues + [{"code": "reviewer_comment", "slide": i.slide, "message": i.problem} for i in comments_left]
    if reviewed is False:
        open_issues.append({"code": "review_not_completed", "message": "מודל המשוב לא סיים לבדוק את הסבב האחרון. אפשר להריץ שוב"})
    if rounds and rounds[-1]["agent_error"]:        # the cause itself, not only "no deck"
        open_issues.append({"code": "agent_error", "message": rounds[-1]["agent_error"]})
    status = "failed" if last_issues else "needs_review" if open_issues else "passed"
    summary = {
        "run_id": state.run_id, "status": status, "stop_reason": stop,
        "final_round": None if last_issues else rounds[-1]["round"], "last_passing_round": best,
        "rounds": len(rounds), "repair_rounds_used": max(0, len(rounds) - 1),
        "open_issues": open_issues, "last_review_completed": reviewed,
        "unverified_comments": [f"{i['slide']}: {i['problem']}" for i in trace.unverified],
        "powerpoint_check": rounds[-1]["deterministic"]["powerpoint"] if rounds else "skipped",
        "agent_model": config.MODEL_NAME, "agent_model_calls": trace.model_calls, "agent_tokens": trace.tokens,
        "review_model": config.REVIEW_MODEL_NAME, "review_calls": review_calls,
        "minutes": round((time.time() - start) / 60, 1)}
    trace.write("end", **summary)
    (state.run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return summary


# ---------- evidence that the skill was used ----------

def read_trace(path: Path) -> tuple[list[dict], int]:
    """The records of a log, and how many lines are damaged. Before the lock in Trace, two records could overlap."""
    records, damaged = [], 0
    for line in path.read_bytes().splitlines():
        try:
            records.append(json.loads(line.decode("utf-8")))
        except ValueError:
            damaged += 1
    return records, damaged


def skill_evidence(run_dir: Path) -> dict:
    """What the trace and the outline show about the skill. None of these rules appears in the system prompt."""
    events, _ = read_trace(run_dir / "trace.jsonl")
    tools = [e for e in events if e["event"] == "tool"]
    reads = [e for e in tools if e["tool"] == "read_file" and "/skills/" in str(e["args"].get("file_path"))]
    first_save = next((e["time"] for e in tools if e["tool"] == "save_slides"), "")
    outline = load_outline(run_dir / "outline.json")
    structure = ["title", "objectives", "architecture", "concept", "code", "code", "limits", "concept", "code", "code",
                 "limits", "concept", "code", "limits", "concept", "code", "limits", "comparison", "comparison",
                 "process", "concept", "concept", "summary", "sources"]
    return {
        "skill_files_read": [e["args"]["file_path"] for e in reads],
        "read_before_first_save": bool(reads) and reads[0]["time"] <= first_save,
        "skill_fully_returned": any(e.get("skill_fully_returned") for e in reads),
        "skill_version_returned": next((e["skill_version_returned"] for e in reads if e.get("skill_version_returned")), None),
        "skill_version_in_outline": outline.skill_version,
        "structure_matches_skill_table": [s.kind for s in outline.slides] == structure,
        "ids_s01_s24": [s.id for s in outline.slides] == [f"s{n:02d}" for n in range(1, 25)],
        "all_code_ascii": all(s.code.isascii() for s in outline.slides if s.code),
        "no_long_dash_or_exclamation": not any(c in plain(s.title + s.notes + "".join(s.bullets))
                                               for s in outline.slides for c in "\u2013\u2014\u2015!"),
        "rules_in_system_prompt": any(w in SYSTEM_PROMPT for w in ["s01", "ASCII", "24", "limits", "version"]),
    }
