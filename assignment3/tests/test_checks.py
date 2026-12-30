"""Tests without a model and without an API key: paths, outline checks, the builder and the round limits."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from pptx import Presentation
from small_outline import small_outline

import config
import examples
import pipeline
import run_agent
from agent_tools import RunState, build_from_spec, make_tools
from builder import LATIN, build_presentation
from checks import check_branch, check_deck, check_outline
from examples import guard, run_slide
from paths import PathError, check_output_name, resolve_inside
from schema import Branch, load_outline, load_sources, save_outline

SOURCES = load_sources(config.WORKSPACE)
BRIEF = json.loads((config.WORKSPACE / "brief.json").read_text(encoding="utf-8"))


@pytest.fixture
def final():
    """The submitted outline, written by the agent."""
    return load_outline(config.SUBMISSION / "outline.json")


@pytest.fixture
def workspace(tmp_path):
    for name in ("brief.json", "sources.json", "source_notes.md"):
        (tmp_path / name).write_bytes((config.WORKSPACE / name).read_bytes())
    skill = tmp_path / "skills" / "four-levels-he-deck" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_bytes(config.SKILL_FILE.read_bytes())
    return tmp_path


@pytest.fixture(autouse=True, scope="session")
def run_each_example_once():
    """Many tests check the same outline. The same code gives the same output, so each example really runs once."""
    real, done = examples.run_slide, {}

    def cached(slide, by_id):
        key = tuple(s.code for s in examples.chain(slide, by_id))
        if key not in done:
            done[key] = real(slide, by_id)
        return done[key]
    patch = pytest.MonkeyPatch()
    patch.setattr(examples, "run_slide", cached)
    yield
    patch.undo()


def codes(issues):
    return {i.code for i in issues}


def check(outline):
    return codes(check_outline(outline, SOURCES, run_code=False))


# ---------- paths ----------

@pytest.mark.parametrize("name", ["../x.pptx", "/x.pptx", "a/b.pptx", "a\\b.pptx", "C:x.pptx", "x.txt", "", "..pptx", "con.pptx"])
def test_output_name_rejected(name):
    with pytest.raises(PathError):
        check_output_name(name)


@pytest.mark.parametrize("path", ["/../.env", "../x", "/a/../../x", "C:/x", "//server/share", "~/x", "\\\\server\\x", ""])
def test_path_outside_workspace_rejected(path, tmp_path):
    with pytest.raises(PathError):
        resolve_inside(tmp_path, path)


def test_path_inside_workspace(tmp_path):
    assert resolve_inside(tmp_path, "/runs/a/outline.json") == (tmp_path / "runs/a/outline.json").resolve()


# ---------- outline ----------

def test_final_outline_passes(final):
    assert check_outline(final, SOURCES) == []


def test_missing_level(final):
    final.slides = [s for s in final.slides if s.level != 3]
    assert "missing_level" in check(final)


def test_two_content_slides_are_not_enough(final):
    final.slides.remove(next(s for s in final.slides if s.level == 4 and s.kind == "concept"))
    assert "missing_level" in check(final)


@pytest.mark.parametrize("field, value, expected", [
    ("notes", "https://example.com " * 5, "notes_length"),
    ("notes", "", "notes_length"),
    ("sources", [], "missing_source"),
    ("sources", ["wikipedia"], "unknown_source"),
    ("title", "TODO להשלים", "placeholder"),
    ("expected_output", "TBD", "placeholder"),
    ("code_input", "<course code>", "placeholder"),
    ("code", "def broken(:\n    pass", "syntax"),
    ("code", "print(never_defined)", "undefined_name"),
    ("code", "x = 1\n" * 30, "code_too_long"),
    ("code", "print('שלום')", "code_not_ascii"),
    ("code_input", None, "missing_field"),
    ("depends_on", ["s23"], "bad_dependency"),
    ("output_kind", "illustrative", "output_kind"),
    ("code_input", "{'code': 'DB999'}", "input_mismatch"),
    ("code", 'llm = ChatOpenAI(model="gpt-4o-mini")', "hardcoded_model"),
    ("bullets", ["הבקשה נמצאת ב-`reqst.tool_calls`"], "name_not_in_code"),
    ("code", "import json\nprint('AI101')", "unused_import"),
    ("bullets", ["הקוד `course_lookup.invoke(call[\"args\"])` רץ"], "inline_code_too_long"),
    ("code", "x = 1; print(x)", "semicolon"),
    ("title", "מה שתכנ\u05b7נו", "style"),
    ("title", "הכוח העוצמתי של הסוכן", "style"),
    ("notes", "חשוב לציין שהכלי מקומי. " * 6, "style"),
    ("bullets", ["קודם בודקים \u2014 ואז בונים", "שנייה", "שלישית"], "style"),
    ("bullets", ["קודם בודקים -> ואז בונים", "שנייה", "שלישית"], "style"),
    ("bullets", ["\u201cציטוט\u201d", "שנייה\u2026", "שלישית"], "style"),
    ("bullets", ["סימן כיוון \u200fנסתר", "שנייה", "שלישית"], "style"),
    ("title", "`create_agent` במקום לולאה אד-הוק", "style"),
])
def test_broken_field_is_found(final, field, value, expected):
    slide = next(s for s in final.slides if s.kind == "code" and s.runs_locally)
    setattr(slide, field, value)
    assert expected in check(final)


def test_level_names_are_required(final):
    next(s for s in final.slides if s.kind == "architecture").layers[0].name = "רמה 1"
    assert "level_names" in check(final)


def test_notes_written_by_formula(final):
    for s in final.slides[:7]:
        s.notes = f"הקשר לשקופית הקודמת הוא {s.notes}"
    assert "notes_formula" in check(final)


def test_notes_that_open_with_the_same_word(final):
    for s in final.slides[:4]:
        s.notes = f"כאן {s.notes}"
    assert "notes_formula" in check(final)


def test_notes_that_repeat_a_linking_phrase(final):
    for s in final.slides[4:8]:
        s.notes += " ביחס לרמה הקודמת."
    assert "notes_formula" in check(final)


def test_placeholder_in_api_box(final):
    next(s for s in final.slides if s.api).api = "create_agent(TODO)"
    assert "placeholder" in check(final)


def test_memory_example_needs_two_calls(final):
    slide = next(s for s in final.slides if "checkpointer" in (s.code or ""))
    slide.code = "agent = create_agent(model=llm, checkpointer=InMemorySaver())\nagent.invoke({})"
    assert "memory_one_call" in check(final)


def test_review_without_real_quote_is_dropped(monkeypatch, workspace, final):
    """A model comment with an invented quote never reaches the agent."""
    title = final.slides[3].title
    items = [dict(slide="s04", slide_quote=q, notes_quote=n, severity="must_fix", problem="x", fix="y")
             for q, n in [(title, ""), (f"{title[:8]}...{title[-6:]}.", ""), ("משפט שלא קיים בשקופית", ""),
                          (title, "words that are not in the notes"), ("...", "")]]

    class Reviewer:
        def with_structured_output(self, schema):
            return self

        def invoke(self, _):
            return pipeline.Review(items=items)

    monkeypatch.setattr(pipeline, "ChatOpenAI", lambda **_: Reviewer())
    state = RunState("review", workspace)
    trace = pipeline.Trace(state)
    assert len(pipeline.review_outline(final, state, trace).items) == 2
    assert len(trace.unverified) == 3        # kept for a person to read
    logged = json.loads(trace.path.read_text(encoding="utf-8").splitlines()[-1])
    assert [e["slide"] for e in logged["evidence"]] == ["s04", "s04"] and len(logged["unverified"]) == 3


# Four source notes as they were in the run 2_comments. The reviewer quoted them, and the exact comparison refused it.
NOTES = pipeline.SourceNotes("""- אחרי השמירה הקובץ נפתח מחדש ונבדקים: מספר שקופיות, כותרות והערות, RTL ו-LTR, גבולות, גופן וגודל, וגלישת טקסט. [python-pptx]
- לכל היותר שני סבבי תיקון אחרי הבנייה הראשונה. כל סבב נשמר בתיקייה נפרדת עם ה-spec והדוח שלו. קוד Python מנהל את הגבול, לא המודל. [lecture5]
- משוב של מודל נרשם בנפרד ולא קובע אם הקובץ תקין. סטטוס הריצה: `passed` אם הבדיקות עברו ואין הערה פתוחה, `needs_review` אם הקובץ תקין אבל נשארה הערה פתוחה או שהמשוב לא הושלם, `failed` אם הסבב האחרון לא עבר את הבדיקות. [lecture5]
- הדוגמאות המקומיות רצות בפועל, והפלט שלהן מסומן "נמדד בהרצה". דוגמאות שצריכות מודל מסומנות "להמחשה". [lecture5]""", SOURCES)


def test_comments_refused_in_a_real_run_are_now_traced():
    """The three comments are read from the submitted log, so the quotes are the ones the model really wrote."""
    log = (config.SUBMISSION / "runs" / "2_comments" / "trace.jsonl").read_text(encoding="utf-8")
    refused = [item for line in log.splitlines() for item in json.loads(line).get("unverified", [])]
    found = [(item["slide"], NOTES.trace(item["notes_quote"])) for item in refused]
    assert found == [("s20", {"lines": [2], "sources": ["lecture5"]}),
                     ("s20", {"lines": [2, 3], "sources": ["lecture5"]}),
                     ("s22", {"lines": [1, 4], "sources": ["lecture5", "python-pptx"]})]


@pytest.mark.parametrize("quote", [
    "לכל היותר שלושה סבבי תיקון אחרי הבנייה הראשונה",       # one word changed
    "לא לכל היותר שני סבבי תיקון אחרי הבנייה הראשונה",      # an added negation
    "משוב של מודל נרשם בנפרד וקובע אם הקובץ תקין",          # a removed negation
    "לא המודל ... לכל היותר שני סבבי תיקון אחרי הבנייה",     # the parts are in the wrong order
    "לכל היותר שני סבבי תיקון אחרי הבנייה הראשונה [made-up]",
    "...", "", "קוד",
])
def test_quote_that_the_notes_do_not_support_is_refused(quote):
    assert NOTES.trace(quote) is None


def test_quote_may_include_the_source_id():
    assert NOTES.trace("לכל היותר שני סבבי תיקון ... לא המודל. [lecture5]")["sources"] == ["lecture5"]


def test_repair_limit_must_be_on_the_slide_itself(final):
    process = next(s for s in final.slides if s.kind == "process")
    assert "repair_limit" not in check(final)
    process.bullets = [b.replace("הבנייה הראשונה", "הבנייה") for b in process.bullets]
    assert "repair_limit" in check(final)       # the notes still say it, and that is not enough


def test_code_brackets_are_not_taken_for_source_ids():
    notes = pipeline.SourceNotes("- create_agent(tools=[course_lookup]) returns a graph. [lab3, docs-agents]", SOURCES)
    assert notes.trace("tools=[course_lookup]) returns a graph")["sources"] == ["docs-agents", "lab3"]
    assert notes.trace("create_agent(tools=) returns a graph") is None


def test_duplicate_id(final):
    final.slides[5] = final.slides[5].model_copy(update={"id": final.slides[4].id})
    assert "duplicate_id" in check(final)


def test_wrong_expected_output_is_found():
    outline = small_outline()
    outline.by_id()["s04"].expected_output = "something else"
    assert "output_mismatch" in codes(check_outline(outline, SOURCES))


# ---------- running code ----------

@pytest.mark.parametrize("code", ["import subprocess", "import os\nos.system('dir')", "open('x')", "eval('1')",
                                  "from shutil import rmtree", "__import__('socket')",
                                  "import os\nprint(os.listdir('.'))", "from os import listdir", "import os.path",
                                  "import os as o\no.listdir('.')", "print(().__class__)"])
def test_guard_refuses(code):
    assert guard(code)


def test_examples_run_without_api_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    slide = small_outline().by_id()["s04"]
    slide.code = "import os\nprint(os.environ.get('OPENAI_API_KEY'))"
    assert run_slide(slide, {"s04": slide}) == (True, "None")


def run_code(code):
    slide = small_outline().by_id()["s04"]
    slide.code = code
    return run_slide(slide, {"s04": slide})


def test_example_cannot_touch_files_outside_its_folder(tmp_path):
    """The code uses only pathlib, which is allowed. The audit hook blocks the access itself."""
    target = tmp_path / "target.txt"
    target.write_text("original")
    path = target.as_posix()
    for action in (f"Path('{path}').read_text()", f"Path('{path}').write_text('x')", f"Path('{path}').touch()",
                   f"list(Path('{tmp_path.as_posix()}').iterdir())", f"Path('{tmp_path.as_posix()}/new').mkdir()",
                   "Path('../escaped.txt').write_text('x')"):
        ok, output = run_code(f"from pathlib import Path\n{action}")
        assert not ok and "blocked" in output, action
    assert target.read_text() == "original" and [p.name for p in tmp_path.iterdir()] == ["target.txt"]


def test_example_can_use_its_own_folder_but_not_the_network():
    assert run_code("from pathlib import Path\nPath('a.txt').write_text('hi')\nprint(Path('a.txt').read_text())") == (True, "hi")
    ok, output = run_code("from langchain_openai import ChatOpenAI\n"
                          "ChatOpenAI(model='x', api_key='x', max_retries=0, timeout=5).invoke('hi')")
    assert not ok and "Connection error" in output


# ---------- the file ----------

def test_one_file_holds_all_slides_and_reopens(tmp_path):
    outline = small_outline()
    deck = build_presentation(outline, SOURCES, BRIEF, tmp_path / "deck.pptx")
    assert len(Presentation(str(deck)).slides) == len(outline.slides)
    assert check_deck(deck, outline, SOURCES, BRIEF) == []


@pytest.mark.parametrize("text, latin", [
    ("לא על כל קוד Python.", ["Python"]), ("מקור lab1, וגם Lab 2: LangGraph", ["lab1", "Lab 2: LangGraph"]),
    ("הכלי @tool ואז compile()", ["@tool", "compile()"]), ("הקובץ slide_kit.py.", ["slide_kit.py"]),
    ("ה\u2011Skill וה\u2011API", ["Skill", "API"]), ("python-pptx, בדיקה", ["python-pptx"])])
def test_latin_runs_leave_sentence_punctuation_outside(text, latin):
    assert LATIN.findall(text) == latin


def test_existing_file_is_not_overwritten(tmp_path):
    target = tmp_path / "deck.pptx"
    build_presentation(small_outline(), SOURCES, BRIEF, target)
    with pytest.raises(FileExistsError):
        build_presentation(small_outline(), SOURCES, BRIEF, target)


def test_corrupt_and_missing_files(tmp_path):
    bad = tmp_path / "deck.pptx"
    assert codes(check_deck(bad, small_outline(), SOURCES, BRIEF)) == {"file_missing"}
    bad.write_text("not a pptx")
    assert codes(check_deck(bad, small_outline(), SOURCES, BRIEF)) == {"cannot_open"}


def tampered(tmp_path, change):
    """Change a valid file after the build, to show that the check reads the file and does not trust the builder."""
    outline = small_outline()
    deck = build_presentation(outline, SOURCES, BRIEF, tmp_path / "deck.pptx")
    prs = Presentation(str(deck))
    change({s.name: s for s in prs.slides[3].shapes}, prs.slides[3])
    prs.save(str(deck))
    return codes(check_deck(deck, outline, SOURCES, BRIEF))


@pytest.mark.parametrize("expected, change", [
    ("not_rtl", lambda s, _: s["he:title"].text_frame.paragraphs[0]._p.pPr.set("rtl", "0")),
    ("code_not_ltr", lambda s, _: s["code:main"].text_frame.paragraphs[0]._p.pPr.set("rtl", "1")),
    ("code_font", lambda s, _: setattr(s["code:main"].text_frame.paragraphs[0].runs[0].font, "name", "Arial")),
    ("font_too_small", lambda s, _: setattr(s["he:title"].text_frame.paragraphs[0].runs[0].font, "size", 101600)),
    ("out_of_bounds", lambda s, _: setattr(s["code:main"], "left", 9_000_000)),
    ("title_mismatch", lambda s, _: setattr(s["he:title"].text_frame.paragraphs[0].runs[0], "text", "אחר")),
    ("notes_mismatch", lambda _, slide: setattr(slide.notes_slide.notes_text_frame, "text", "אחר")),
    ("code_mismatch", lambda s, _: setattr(s["code:main"].text_frame.paragraphs[3].runs[0], "text", '"AI101"')),
])
def test_change_in_file_is_found(tmp_path, expected, change):
    assert expected in tampered(tmp_path, change)


def deck_for_tampering(tmp_path, change):
    """Build a deck, apply change to every slide, and return the issue codes found for each slide."""
    outline = small_outline()
    outline.by_id()["s03"].branch = Branch(options=["answer", "unknown"], labels=["נמצא", "חסר"], then="סיום")
    deck = build_presentation(outline, SOURCES, BRIEF, tmp_path / "deck.pptx")
    prs = Presentation(str(deck))
    touched = {slide.name: name for slide in prs.slides if (name := change(slide))}
    prs.save(str(deck))
    issues = check_deck(deck, outline, SOURCES, BRIEF)
    return touched, {sid: {i.code for i in issues if i.slide == sid} for sid in touched}


@pytest.mark.parametrize("index", range(16))
def test_changed_text_is_found_in_every_box(tmp_path, index):
    def change(slide):
        boxes = [s for s in slide.shapes if s.has_text_frame and s.text_frame.text]
        if index < len(boxes):
            boxes[index].text_frame.paragraphs[0].runs[0].text = "שונה"
            return boxes[index].name
    touched, found = deck_for_tampering(tmp_path, change)
    for sid, name in touched.items():
        assert found[sid] & {"text_mismatch", "title_mismatch", "code_mismatch"}, (sid, name)


@pytest.mark.parametrize("index", range(24))
def test_deleted_shape_is_reported_without_crashing(tmp_path, index):
    """Delete one shape from every slide: a text box, a table or an arrow."""
    def change(slide):
        parts = [s for s in slide.shapes if s.name.split(":")[0] in ("he", "code", "table", "footer")
                 or any(w in s.name for w in ("arrow", "option", "join", "back"))]
        if index < len(parts):
            name = parts[index].name
            parts[index]._element.getparent().remove(parts[index]._element)
            return name
    touched, found = deck_for_tampering(tmp_path, change)
    for sid, name in touched.items():
        assert "missing_shape" in found[sid], (sid, name)


def test_changed_table_link_and_added_text_are_found(tmp_path):
    def change(slide):
        for shape in slide.shapes:
            if shape.name == "table:main":
                cell = shape.table.cell(2, 1)
                if slide.name == "s08":
                    cell.text_frame.paragraphs[0].runs[0].hyperlink.address = "https://example.com"
                else:
                    cell.text_frame.paragraphs[0].runs[0].text = "אחר"
                return shape.name
        if slide.name == "s05":
            slide.shapes.add_textbox(0, 0, 900000, 300000).text_frame.text = "extra"
            return "extra"
    _, found = deck_for_tampering(tmp_path, change)
    assert "table_mismatch" in found["s06"] and "link_mismatch" in found["s08"] and "unexpected_shape" in found["s05"]


@pytest.mark.parametrize("change", [dict(back_to="אין כזאת"), dict(back_to=None), dict(then="סיום")])
def test_bad_branch_is_found(change):
    slide = small_outline().by_id()["s07"]
    assert not check_branch(slide)
    slide.branch = slide.branch.model_copy(update=change)
    assert check_branch(slide)
    slide.branch = None
    assert check_branch(slide)


@pytest.mark.parametrize("change", ["swap", "remove"])
def test_slides_in_wrong_place_are_found(tmp_path, change):
    outline = small_outline()
    deck = build_presentation(outline, SOURCES, BRIEF, tmp_path / "deck.pptx")
    prs = Presentation(str(deck))
    order = prs.slides._sldIdLst
    slide = order[2]
    order.remove(slide)
    if change == "swap":
        order.append(slide)
    prs.save(str(deck))
    found = codes(check_deck(deck, outline, SOURCES, BRIEF))
    assert "slide_order" in found and ("slide_count" in found) == (change == "remove")


def test_wrong_author_on_title_slide_is_found(tmp_path):
    deck = build_presentation(small_outline(), SOURCES, BRIEF, tmp_path / "deck.pptx")
    assert "text_mismatch" in codes(check_deck(deck, small_outline(), SOURCES, {**BRIEF, "authors": "Someone Else"}))


def test_overflow_is_found(tmp_path):
    outline = small_outline()
    outline.by_id()["s05"].limitation = "משפט ארוך מאוד שחוזר על עצמו שוב ושוב בלי סיבה. " * 8
    deck = build_presentation(outline, SOURCES, BRIEF, tmp_path / "deck.pptx")
    assert "text_overflow" in codes(check_deck(deck, outline, SOURCES, BRIEF))


# ---------- agent limits ----------

def test_tool_refuses_bad_spec_and_second_build(workspace, final):
    state = RunState("t1", workspace)
    save, validate, build = make_tools(state)
    slides = [s.model_dump() for s in final.slides]
    save.invoke({"slides": slides[:5], "skill_version": "1"})
    refused = build.invoke({"spec_path": state.virtual_outline, "output_name": "deck.pptx"})
    assert refused["status"] == "failed" and refused["path"] is None and state.build is None
    save.invoke({"slides": slides[5:], "skill_version": "1"})
    first = build.invoke({"spec_path": state.virtual_outline, "output_name": "deck.pptx"})
    assert first["status"] == "passed" and first["slide_count"] == len(slides)
    second = build.invoke({"spec_path": state.virtual_outline, "output_name": "again.pptx"})
    assert second["checks"][0]["code"] == "already_built"


def test_build_rejects_escape(workspace):
    result = build_from_spec("/brief.json", "../out.pptx", workspace, workspace / "runs", SOURCES, BRIEF)
    assert result["checks"][0]["code"] == "path_rejected"
    assert not list(workspace.parent.glob("*.pptx"))


class ScriptedModel(GenericFakeChatModel):
    """Returns scripted messages instead of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


def run_with(monkeypatch, workspace, messages, reviews=None, **kwargs):
    """reviews: for each call to the reviewer, a list of slides with a must_fix comment, or an exception."""
    def reviewer(outline, state, trace):
        answer = reviews.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return pipeline.Review(items=[dict(slide=s, slide_quote="x", notes_quote="", severity="must_fix",
                                           problem="טעות", fix="לתקן") for s in answer])
    monkeypatch.setattr(pipeline, "review_outline", reviewer)
    monkeypatch.setattr(config, "WORKSPACE", workspace)
    monkeypatch.setattr(pipeline, "ChatOpenAI", lambda **_: ScriptedModel(messages=iter(messages)))
    monkeypatch.setattr(pipeline, "RunState", lambda run_id: RunState(run_id, workspace))
    return pipeline.run_pipeline("t", use_powerpoint=False, review=reviews is not None, **kwargs)


def call(name, **args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"c{id(args)}"}])


def test_loop_stops_after_two_repairs_without_false_success(monkeypatch, workspace):
    """An agent that only announces success and builds nothing."""
    result = run_with(monkeypatch, workspace, [AIMessage("המצגת מוכנה!")] * 10)
    assert result["status"] == "failed" and result["rounds"] == 3 and result["stop_reason"] == "repair_limit"
    assert result["open_issues"][0]["code"] == "no_deck"


def test_repair_round_fixes_a_layout_failure(monkeypatch, workspace, final):
    """Round 0 is built with overflowing text, the report goes back to the agent, and round 1 passes."""
    good = [s.model_dump() for s in final.slides]
    index = next(i for i, s in enumerate(good) if s["kind"] == "limits")
    bad = [dict(s) for s in good]
    bad[index]["limitation"] = "\n".join(["שורה קצרה."] * 9)    # passes check_outline, found only in the file
    build = dict(spec_path="/runs/t/outline.json", output_name="deck.pptx")
    result = run_with(monkeypatch, workspace, [
        call("save_slides", slides=bad, skill_version="1"), call("build_deck", **build), AIMessage("נבנה"),
        call("save_slides", slides=[good[index]], skill_version="1"), call("build_deck", **build), AIMessage("תוקן")])
    assert result["status"] == "passed" and result["final_round"] == 1
    reports = [json.loads((workspace / f"runs/t/round_{n}/report.json").read_text(encoding="utf-8")) for n in (0, 1)]
    assert "text_overflow" in {i["code"] for i in reports[0]["deterministic"]["issues"]}
    assert reports[1]["changed_since_previous"] == {good[index]["id"]: ["limitation"]}


def rounds_of(final, *versions):
    """A script for the agent: in each round save one version, build it and announce that it is done."""
    build = dict(spec_path="/runs/t/outline.json", output_name="deck.pptx")
    out = []
    for slides in versions:
        out += [call("save_slides", slides=slides, skill_version="1"), call("build_deck", **build), AIMessage("הכול מוכן")]
    return out


@pytest.fixture
def versions(final):
    """(valid, overflowing): the second one passes check_outline and fails the file check."""
    good = [s.model_dump() for s in final.slides]
    bad = [dict(s) for s in good]
    next(s for s in bad if s["kind"] == "limits")["limitation"] = "\n".join(["שורה קצרה."] * 9)
    return good, bad


def test_failed_repair_after_good_round_is_not_success(monkeypatch, workspace, final, versions):
    """Round 0 passed, the review found a mistake and both repairs failed. The old round is listed; the status is failed."""
    good, bad = versions
    result = run_with(monkeypatch, workspace, rounds_of(final, good, bad, bad), reviews=[["s05"]])
    assert result["status"] == "failed" and result["stop_reason"] == "repair_limit"
    assert result["final_round"] is None and result["last_passing_round"] == 0
    assert {"text_overflow", "reviewer_comment"} <= {i["code"] for i in result["open_issues"]}


def test_last_round_is_reviewed_too(monkeypatch, workspace, final, versions):
    good, _ = versions
    result = run_with(monkeypatch, workspace, rounds_of(final, good, good, good), reviews=[["s05"], ["s05"], ["s05"]])
    assert result["review_calls"] == 3 and result["status"] == "needs_review" and result["final_round"] == 2
    assert [i["code"] for i in result["open_issues"]] == ["reviewer_comment"]


def test_verified_fix_in_last_round_passes(monkeypatch, workspace, final, versions):
    good, bad = versions
    result = run_with(monkeypatch, workspace, rounds_of(final, good, bad, good), reviews=[["s05"], []])
    assert result["status"] == "passed" and result["final_round"] == 2 and result["open_issues"] == []


def test_comment_stays_open_when_review_fails(monkeypatch, workspace, final, versions):
    good, _ = versions
    result = run_with(monkeypatch, workspace, rounds_of(final, good, good, good),
                      reviews=[["s05"], TimeoutError(), TimeoutError()])
    assert result["status"] == "needs_review" and result["last_review_completed"] is False


def test_missing_review_is_not_success(monkeypatch, workspace, final, versions):
    """The file is valid and there are no comments, but only because the reviewer never answered."""
    result = run_with(monkeypatch, workspace, rounds_of(final, versions[0]), reviews=[TimeoutError()])
    assert result["status"] == "needs_review" and result["stop_reason"] == "review_not_completed"
    assert [i["code"] for i in result["open_issues"]] == ["review_not_completed"]


def test_crash_after_the_build_is_not_success(monkeypatch, workspace, final, versions):
    def crash():
        yield from rounds_of(final, versions[0])[:2]
        raise ConnectionError("network down")
    result = run_with(monkeypatch, workspace, crash(), reviews=[[]])
    assert result["status"] == "needs_review" and result["stop_reason"] == "agent_error"
    assert result["powerpoint_check"] == "skipped"


@pytest.mark.parametrize("limit, full", [(1000, True), (20, False)])
def test_trace_shows_whether_the_whole_skill_was_read(monkeypatch, workspace, limit, full):
    read = call("read_file", file_path="/skills/four-levels-he-deck/SKILL.md", limit=limit)
    run_with(monkeypatch, workspace, [read, *[AIMessage("סיימתי")] * 9])
    lines = (workspace / "runs/t/trace.jsonl").read_text(encoding="utf-8").splitlines()
    event = next(e for e in map(json.loads, lines) if e["event"] == "tool")
    version = config.SKILL_FILE.read_text(encoding="utf-8").split('version: "')[1].split('"')[0]
    assert event["skill_fully_returned"] is full and event["skill_version_returned"] == version


def test_parallel_tool_calls_do_not_damage_the_log_or_the_outline(workspace, final):
    """The agent may call several tools in one turn, and LangGraph runs them in threads."""
    state = RunState("parallel", workspace)
    trace, save = pipeline.Trace(state), make_tools(state)[0]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: trace.write("tool", number=n, result="שלום " * (n % 90)), range(400)))
        list(pool.map(lambda s: save.invoke({"slides": [s.model_dump()], "skill_version": "1"}), final.slides))
    records, damaged = pipeline.read_trace(trace.path)
    assert damaged == 0 and sorted(r["number"] for r in records) == list(range(400))
    assert len(load_outline(state.outline_path).slides) == len(final.slides)


def test_damaged_log_line_is_counted_and_the_rest_is_read(tmp_path):
    log = tmp_path / "trace.jsonl"
    log.write_bytes('{"event": "start"}\n'.encode() + b'\xa6 cut", "x": 1}\n' + '{"event": "end"}\n'.encode())
    assert pipeline.read_trace(log) == ([{"event": "start"}, {"event": "end"}], 1)


def test_publish_refuses_to_replace_a_log(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(config, "SUBMISSION", tmp_path / "submission")
    (tmp_path / "runs/run_x").mkdir(parents=True)
    (tmp_path / "runs/run_x/summary.json").write_text('{"status": "passed", "final_round": 0}')
    old = tmp_path / "submission/runs/1_create/trace.jsonl"
    old.parent.mkdir(parents=True)
    old.write_text("old log")
    with pytest.raises(SystemExit):
        run_agent.publish({"1_create": "run_x"})
    assert old.read_text() == "old log"


def test_agent_error_is_reported(monkeypatch, workspace):
    """For example when the credit runs out: the cause appears in the summary."""
    def broken():
        raise ConnectionError("no credits")
        yield
    result = run_with(monkeypatch, workspace, broken())
    assert result["status"] == "failed" and result["stop_reason"] == "agent_error"
    assert "no credits" in result["open_issues"][-1]["message"]


def test_time_limit_stops_inside_a_round(monkeypatch, workspace):
    """The model never stops calling tools. The limit stops it inside round 0, not only before round 1."""
    monkeypatch.setattr(config, "MAX_MINUTES", 0.01)

    def slow():
        while True:
            time.sleep(0.25)
            yield call("validate_outline", spec_path="/brief.json")
    result = run_with(monkeypatch, workspace, slow())
    assert result["status"] == "failed" and result["stop_reason"] == "time_or_call_limit" and result["rounds"] == 1
    assert result["agent_model_calls"] < config.MODEL_CALLS_PER_ROUND
    assert '"event": "time_limit"' in (workspace / "runs/t/trace.jsonl").read_text(encoding="utf-8")


def test_outline_round_trip(tmp_path):
    save_outline(small_outline(), tmp_path / "o.json")
    assert load_outline(tmp_path / "o.json") == small_outline()
