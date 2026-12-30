"""Deterministic acceptance checks. No model calls here.

check_outline checks the spec before the build. check_deck reopens the saved PPTX and checks the file itself,
not what the builder meant to write.
"""

import ast
import io
import re
import tokenize
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Pt

import examples
import textfit
from builder import CARDS, CODE_FONT, HE_FONT, MIN_SIZE, ORIGIN, OUTPUT, SOURCE_HEADERS, section
from schema import LEVELS, Issue, Outline, Slide, plain

MIN_SLIDES, MAX_SLIDES = 20, 24
NOTES_WORDS = (20, 60)
MAX_CODE_LINES, MAX_CODE_WIDTH = 18, 70
MAX_TITLE = 48
MAX_INLINE_CODE = 28       # width of the column beside the code, in Consolas 16

MAX_SAME_OPENING = 3       # slides whose notes may start with the same word
MAX_SAME_LINK = 3          # slides whose notes may use the same linking phrase

# The list in references/writing.md: slogans and filler
SLOGANS = re.compile("עוצמתי|חדשני|מהפכני|קסם|יוקרה|פורץ דרך|הוליסטי|סינרגיה|חשוב (?:לומר|לציין|לזכור|להדגיש|להבין)|"
                     "ראוי ל|כדאי לציין|לצלול|נצלול|למסגר|חפיסה|אד-הוק|המעבר (?:חשוב|טבעי)|לסיכום|בשורה התחתונה|בעידן|בעולם של היום|"
                     "בנוף המשתנה|מארג עשיר|מפתח מרכזי|מינוף")
# Long dashes, curly quotes, the one-character ellipsis, arrows, exclamation marks, vowel points and hidden characters.
# Code is not checked here, and the direction marks that RTL needs are added later by builder.py.
MARKS = re.compile("[\u2010-\u2015\u2018-\u201f\u2026\u2190-\u21ff\u2794\u279c!\u05b0-\u05bc\u05c1\u05c2\u00a0\u200b-\u200f\ufeff]|[-=]>")
HEBREW = re.compile("[\u0590-\u05ff]")
PLACEHOLDER = re.compile(r"\b(TODO|TBD|FIXME|XXX|lorem ipsum|placeholder)\b|<[a-z_ ]+>|להשלים כאן", re.I)

REQUIRED = {
    "title": ["bullets"], "objectives": ["bullets"], "architecture": ["layers", "bullets"],
    "concept": ["bullets"], "comparison": ["table", "bullets"], "process": ["steps", "bullets"],
    "code": ["code", "code_origin", "code_input", "expected_output", "output_kind", "bullets"],
    "limits": ["expected", "limitation", "use_case", "developer_duty"],
    "summary": ["bullets"], "sources": [],
}
REQUIRED_KINDS = ["title", "objectives", "architecture", "comparison", "process", "summary", "sources"]
LEVEL_KINDS = ["concept", "code", "limits"]     # mechanism and API; code with input; result, limit and use case
LEVEL_API = {1: ["ChatOpenAI", "@tool", "ToolMessage"], 2: ["StateGraph", "add_node", "add_edge", "add_conditional_edges", "END"],
             3: ["create_agent"], 4: ["create_deep_agent", "Skill"]}


def slide_texts(s: Slide) -> list[str]:
    """All the Hebrew text shown on the slide."""
    out = [s.title, *s.bullets, *s.steps, s.expected, s.limitation, s.use_case, s.developer_duty]
    out += [t for layer in s.layers for t in (layer.name, layer.role)]
    if s.table:
        out += [*s.table.headers, *(c for row in s.table.rows for c in row)]
    if s.branch:
        out += [*s.branch.options, *s.branch.labels, s.branch.back_to, s.branch.then]
    return [t for t in out if t]


def code_texts(s: Slide) -> list[str]:
    """Everything the slide shows in the code font."""
    return [t for t in (s.code, s.api, s.code_input, s.expected_output, *(layer.api for layer in s.layers)) if t]


# ---------- before the build ----------

def check_outline(outline: Outline, sources: dict[str, dict], run_code: bool = True) -> list[Issue]:
    issues: list[Issue] = []
    slides, by_id = outline.slides, outline.by_id()

    def add(code, slide, message):
        issues.append(Issue(code=code, slide=slide.id if isinstance(slide, Slide) else slide, message=message))

    # coverage
    if not MIN_SLIDES <= len(slides) <= MAX_SLIDES:
        add("slide_count", None, f"יש {len(slides)} שקופיות, נדרשות {MIN_SLIDES}-{MAX_SLIDES}")
    if len(by_id) != len(slides):
        add("duplicate_id", None, "יש מזהי שקופיות כפולים")
    for kind in REQUIRED_KINDS:
        if not any(s.kind == kind for s in slides):
            add("missing_kind", None, f"חסרה שקופית מסוג {kind}")
    for level, name in LEVELS.items():
        mine = [s for s in slides if s.level == level]
        if len(mine) < 3:
            add("missing_level", None, f"לרמה {level} ({name}) יש {len(mine)} שקופיות תוכן, נדרשות לפחות 3")
        for kind in LEVEL_KINDS:
            if mine and not any(s.kind == kind for s in mine):
                add("missing_kind", None, f"לרמה {level} חסרה שקופית {kind}")
        text = "\n".join(t for s in mine for t in [*slide_texts(s), s.api or "", s.code or ""])
        for api in LEVEL_API[level]:
            if mine and api not in text:
                add("missing_api", None, f"ברמה {level} לא מוזכר {api}")
        if mine and not any("AI101" in (s.code or "") + (s.code_input or "") for s in mine):
            add("scenario", None, f"בקוד של רמה {level} לא מופיע התרחיש המשותף (AI101)")
        if level in (1, 2) and mine and not any(s.output_kind == "measured" for s in mine):
            add("no_measured", None, f"ברמה {level} נדרשת לפחות דוגמה מקומית אחת שרצה בפועל")
    order = [s.level for s in slides if s.level]
    if order != sorted(order):
        add("level_order", None, "הרמות צריכות להופיע בסדר 1, 2, 3, 4")

    for phrase, where in repeated_phrases(slides).items():
        add("notes_formula", None, f"הצירוף {phrase!r} חוזר בהערות של {len(where)} שקופיות: {', '.join(where)}")
    for word, where in repeated_openings(slides).items():
        add("notes_formula", None, f"ההערות של {len(where)} שקופיות נפתחות במילה {word!r}: {', '.join(where)}. "
                                   f"אפשר עד {MAX_SAME_OPENING}")
    for link in ("ביחס ל", "לעומת"):
        where = [s.id for s in slides if link in s.notes]
        if len(where) > MAX_SAME_LINK:
            add("notes_formula", None, f"{link!r} מופיע בהערות של {len(where)} שקופיות: {', '.join(where)}. "
                                       f"אפשר עד {MAX_SAME_LINK}. מסבירים את התוכן ולא את המעבר")
    if slides and slides[0].kind == "title" and "LangChain" not in slides[0].title:
        add("title_topic", slides[0], "כותרת השער צריכה להיות title מה-brief")

    # completeness of each slide
    for s in slides:
        for field in REQUIRED[s.kind]:
            if not getattr(s, field):
                add("missing_field", s, f"בשקופית {s.kind} השדה {field} ריק")
        if bool(s.level) != (s.kind in LEVEL_KINDS and s.level > 0):
            add("wrong_level", s, f"שקופית {s.kind} צריכה level=0")
        if len(s.title) > MAX_TITLE:
            add("title_length", s, f"הכותרת באורך {len(s.title)} תווים, עד {MAX_TITLE}")
        for text in [*slide_texts(s), s.notes, *code_texts(s)]:
            if PLACEHOLDER.search(text):
                add("placeholder", s, f"נשאר טקסט זמני: {PLACEHOLDER.search(text).group()!r}")
        if not HEBREW.search(s.title) or not HEBREW.search(s.notes):
            add("not_hebrew", s, "הכותרת וההערות צריכות להיות בעברית")
        if any(len(t.split()) > 35 for t in slide_texts(s)):
            add("long_paragraph", s, "יש בשקופית פסקה של יותר מ-35 מילים")
        for text in [*slide_texts(s), s.notes]:
            prose = re.sub("`[^`]*`", "", text)
            if found := SLOGANS.search(prose) or MARKS.search(prose):
                add("style", s, f"סיסמה או סימן שלא משתמשים בו: {found.group()!a}" if MARKS.match(found.group())
                    else f"סיסמה או ביטוי מילוי: {found.group()!r}")
        if any(t.count("`") % 2 for t in slide_texts(s)):
            add("backticks", s, "גרש הפוך בלי סגירה")
        words = len(re.sub(r"https?://\S+", "", s.notes).split())
        if not NOTES_WORDS[0] <= words <= NOTES_WORDS[1]:
            add("notes_length", s, f"הערות המרצה הן {words} מילים, נדרשות {NOTES_WORDS[0]}-{NOTES_WORDS[1]}")
        if not s.sources:
            add("missing_source", s, "אין מזהה מקור")
        for source in s.sources:
            if source not in sources:
                add("unknown_source", s, f"המקור {source} לא מופיע ב-sources.json")
        if s.kind == "architecture" and len(s.layers) != 4:
            add("layers", s, f"נדרשות 4 שכבות, יש {len(s.layers)}")
        elif s.kind == "architecture" and [layer.name for layer in s.layers] != list(LEVELS.values()):
            add("level_names", s, f"שמות השכבות צריכים להיות: {', '.join(LEVELS.values())}")
        if s.steps and not (2 if s.branch else 3) <= len(s.steps) <= (5 if s.branch else 6):
            add("steps", s, "בזרימה נדרשות 3-6 תחנות, ועם branch 2-5")
        if len(set(s.steps)) != len(s.steps):
            add("steps", s, "יש שתי תחנות עם אותו שם")
        issues += check_branch(s)
        if s.kind == "process" and not any("הבנייה הראשונה" in b and "לכל היותר שני סבבי תיקון" in b for b in s.bullets):
            add("repair_limit", s, "באחת הנקודות צריך לכתוב שאחרי הבנייה הראשונה יש לכל היותר שני סבבי תיקון")
        if s.kind == "concept" and not 3 <= len(s.bullets) <= 4:
            add("bullet_count", s, f"בשקופית concept נדרשות 3-4 נקודות, יש {len(s.bullets)}")
        if s.table and (any(len(r) != len(s.table.headers) for r in s.table.rows)
                        or not 2 <= len(s.table.headers) <= 5 or not 1 <= len(s.table.rows) <= 6):
            add("table_shape", s, "הטבלה לא אחידה, או חורגת מ-5 עמודות ו-6 שורות")
        if s.kind == "code" and s.code:
            issues += check_code(s, by_id)

    comparison = [s for s in slides if s.kind == "comparison" and s.table]
    if comparison and not any(len(s.table.rows) == 4 and all(LEVELS[n] in row[0] for n, row in enumerate(s.table.rows, 1))
                              for s in comparison):
        add("level_names", comparison[0], f"בטבלת ההשוואה נדרשת שורה לכל רמה, לפי הסדר ועם השם שלה: {', '.join(LEVELS.values())}")

    if run_code:
        broken = {i.slide for i in issues if i.code in ("syntax", "undefined_name", "bad_dependency")}
        issues += run_local_examples([s for s in slides if s.runs_locally and s.code and s.id not in broken], by_id)
    return issues


def check_branch(s: Slide) -> list[Issue]:
    """Arrows are content: routing, a loop and a conditional repair must not be shown as a straight line."""
    b, problems = s.branch, []
    if b is None:
        need = {("concept", 2): "then", ("concept", 3): "back_to", ("process", 0): "back_to"}.get((s.kind, s.level))
        problems = [f"נדרש branch עם {need}"] if need else []
    else:
        if not s.steps:
            problems.append("branch מגיע אחרי steps, והם חסרים")
        if bool(b.back_to) == bool(b.then):
            problems.append("ב-branch ממלאים בדיוק אחד: back_to או then")
        if b.back_to and b.back_to not in s.steps:
            problems.append(f"back_to צריך להיות תחנה מתוך steps, ולא {b.back_to}")
        if s.level == 2 and not b.then or (s.level == 3 or s.kind == "process") and not b.back_to:
            problems.append("ברמה 2 האפשרויות נפגשות ב-then; ברמה 3 ובתהליך יש חזרה עם back_to")
    return [Issue(code="branch", slide=s.id, message=p) for p in problems]


def repeated_phrases(slides: list[Slide], words: int = 3, limit: int = 5) -> dict[str, list[str]]:
    """Three-word phrases found in the notes of more than five slides: a sign of notes written by formula."""
    found: dict[str, list[str]] = {}
    for s in slides:
        tokens = re.findall(r"[\w'-]+", plain(s.notes))
        for phrase in {" ".join(tokens[i:i + words]) for i in range(len(tokens) - words + 1)}:
            found.setdefault(phrase, []).append(s.id)
    return {p: sorted(ids) for p, ids in found.items() if len(ids) > limit}


def repeated_openings(slides: list[Slide]) -> dict[str, list[str]]:
    """First words that open the notes of too many slides."""
    found: dict[str, list[str]] = {}
    for s in slides:
        if words := re.findall(r"[\w'-]+", plain(s.notes)):
            found.setdefault(words[0], []).append(s.id)
    return {w: ids for w, ids in found.items() if len(ids) > MAX_SAME_OPENING}


def check_code(s: Slide, by_id: dict[str, Slide]) -> list[Issue]:
    def issue(code, message):
        return Issue(code=code, slide=s.id, message=message)

    try:
        ast.parse(s.code)
    except SyntaxError as error:
        return [issue("syntax", f"שגיאת תחביר בשורה {error.lineno}: {error.msg}")]
    out, lines = [], s.code.split("\n")
    if len(lines) > MAX_CODE_LINES:
        out.append(issue("code_too_long", f"{len(lines)} שורות קוד, עד {MAX_CODE_LINES}"))
    if max(map(len, lines)) > MAX_CODE_WIDTH:
        out.append(issue("code_too_wide", f"שורה של {max(map(len, lines))} תווים, עד {MAX_CODE_WIDTH}"))
    if not s.code.isascii():
        out.append(issue("code_not_ascii", "בקוד מותר ASCII בלבד"))
    try:
        parts = examples.chain(s, by_id)
    except ValueError as error:
        return [*out, issue("bad_dependency", str(error))]
    try:
        missing = examples.undefined_names("\n\n".join(p.code for p in parts))
        if missing:
            out.append(issue("undefined_name", f"שמות לא מוגדרים בקוד: {', '.join(missing)}"))
    except SyntaxError:
        out.append(issue("bad_dependency", "יש שגיאת תחביר בשקופית קודמת שהקוד תלוי בה"))
    uses_model = any(re.search(r"ChatOpenAI|\bllm\b|create_agent|create_deep_agent", p.code) for p in parts)
    if s.runs_locally == uses_model:
        out.append(issue("runs_locally", "קוד שמשתמש במודל מסומן runs_locally=false, וקוד מקומי מסומן true"))
    if re.search(r"""ChatOpenAI\(\s*(model\s*=\s*)?["']""", s.code):
        out.append(issue("hardcoded_model", "שם המודל כתוב בקוד. טוענים אותו מ-OPENAI_MODEL"))
    if any(t.type == tokenize.OP and t.string == ";" for t in tokenize.generate_tokens(io.StringIO(s.code).readline)):
        out.append(issue("semicolon", "פקודה אחת בשורה, בלי ;"))
    if unused := examples.unused_imports(s.code):
        out.append(issue("unused_import", f"import שלא משתמשים בו בשקופית: {', '.join(unused)}"))
    full = "\n".join(p.code for p in parts)
    for bullet in s.bullets:
        for name in re.findall(r"`([a-z_]\w*)[.\[]", bullet):      # for example `request.tool_calls`
            if not re.search(rf"\b{name}\b", full):
                out.append(issue("name_not_in_code", f"הנקודה מזכירה {name}, והשם הזה לא מופיע בקוד"))
    for span in re.findall("`([^`]+)`", "\n".join(s.bullets)):
        if len(span) > MAX_INLINE_CODE:
            out.append(issue("inline_code_too_long", f"קטע הקוד {span} באורך {len(span)} תווים, עד {MAX_INLINE_CODE}"))
    if s.level == 1 and re.search(r"\bagent\b", s.code):
        out.append(issue("misleading_name", "ברמה 1 אין סוכן, ולכן לא קוראים למשתנה agent"))
    code_text = _bare(full)
    for line in (s.code_input or "").splitlines():
        if _bare(line) not in code_text:
            out.append(issue("input_mismatch", f"הקלט שמוצג לא מופיע בקוד: {line.strip()}"))
    if "checkpointer" in s.code and not _calls_twice(s.code):
        out.append(issue("memory_one_call", "דוגמת זיכרון צריכה שתי קריאות עם אותו thread_id"))
    if (s.output_kind == "measured") != s.runs_locally:
        out.append(issue("output_kind", "measured רק לקוד שרץ מקומית, illustrative לקוד שצריך מודל"))
    return out


def _bare(text: str) -> str:
    """No spaces or quotation marks, to compare the displayed input with the input in the code."""
    return re.sub(r"""[\s"']+""", "", text)


def _calls_twice(code: str) -> bool:
    tree = ast.parse(code)
    invokes = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "invoke"]
    in_loop = any(n in ast.walk(loop) for loop in ast.walk(tree) if isinstance(loop, ast.For) for n in invokes)
    return len(invokes) >= 2 or in_loop


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", text)


def run_local_examples(slides: list[Slide], by_id) -> list[Issue]:
    issues = []
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda s: examples.run_slide(s, by_id), slides))
    for s, (ok, output) in zip(slides, results):
        if not ok:
            issues.append(Issue(code="code_failed", slide=s.id, message=f"הקוד נכשל בהרצה: {output}"))
        elif normalize(output) != normalize(s.expected_output or ""):
            issues.append(Issue(code="output_mismatch", slide=s.id,
                                message=f"הפלט בפועל שונה מ-expected_output. הפלט בפועל:\n{output}"))
    return issues


# ---------- after the build ----------

def _paragraphs(shape):
    if shape.has_text_frame:
        yield from ((p, shape.name) for p in shape.text_frame.paragraphs)
    if getattr(shape, "has_table", False) and shape.has_table:
        yield from ((p, "he:cell") for row in shape.table.rows for cell in row.cells for p in cell.text_frame.paragraphs)


def _text_height(paras, width_pt: float) -> float:
    total = 0.0
    for p in paras:
        runs = [r for r in p.runs if r.text]
        if not runs:
            continue
        size = max(r.font.size.pt if r.font.size else 18 for r in runs)     # 18 is PowerPoint's default
        family = CODE_FONT if all(r.font.name == CODE_FONT for r in runs) else HE_FONT
        indent = 0.3 * 72 if p._p.pPr is not None and p._p.pPr.get("marL") else 0
        # Code runs are wider than Arial. Add the difference as a safety margin.
        extra = sum(textfit.width(plain(r.text), CODE_FONT, size) - textfit.width(plain(r.text), HE_FONT, size)
                    for r in runs if family == HE_FONT and r.font.name == CODE_FONT)
        lines = textfit.count_lines(plain_keep(p.text), family, size, width_pt - indent, bool(runs[0].font.bold))
        if extra > 0 and lines == 1 and textfit.width(plain(p.text), family, size) + extra > width_pt - indent:
            lines = 2
        total += lines * size * textfit.LINE_HEIGHT + (p.space_after.pt if p.space_after else 0)
    return total


def plain_keep(text: str) -> str:
    """Like plain, but keeps leading spaces (indentation)."""
    return re.sub("[\u200e\u200f]", "", text).replace("\x0b", "\n")


def expected_texts(s: Slide, numbers: dict[str, int], brief: dict) -> dict[str, str]:
    """The name of every text shape, and the text it should hold according to the outline."""
    if s.kind == "title":
        return {"he:title": s.title, "he:subtitle": s.bullets[0], "he:course": brief["course"],
                "he:authors": brief["authors"]}
    out = {"he:title": s.title, "footer:page": f"{numbers[s.id]} / {len(numbers)}"}
    if s.kind != "sources":
        out["footer:sources"] = "מקורות: " + ", ".join(s.sources)
    if section(s):
        out["he:level"] = section(s)
    if s.kind in ("concept", "code", "process"):
        out["he:bullets"] = "\n".join(s.bullets)
    if s.kind in ("concept", "process"):
        out |= {f"he:step{n}": t for n, t in enumerate(s.steps, 1)}
        if s.branch:
            out |= {f"he:option{n}": t for n, t in enumerate(s.branch.options, 1)}
            out |= {f"he:option{n}label": t for n, t in enumerate(s.branch.labels, 1)}
            if s.branch.then:
                out["he:then"] = s.branch.then
    if s.kind == "concept" and s.api:
        out["code:api"] = s.api
    if s.kind in ("objectives", "summary"):
        for n, text in enumerate(s.bullets, 1):
            out |= {f"he:num{n}": str(n), f"he:item{n}": text}
    if s.kind == "architecture":
        for n, layer in enumerate(s.layers, 1):
            out |= {f"he:layer{n}num": str(n), f"he:layer{n}name": layer.name, f"he:layer{n}role": layer.role,
                    f"code:layer{n}api": layer.api}
    if s.kind in ("architecture", "comparison"):
        out["he:takeaway"] = s.bullets[0]
    if s.kind == "code":
        label = ORIGIN[s.code_origin]
        if s.depends_on:
            label += " · ממשיך את שקופית " + ", ".join(str(numbers[d]) for d in s.depends_on)
        out |= {"he:origin": label, "code:main": s.code, "he:input_label": "קלט", "code:input": s.code_input,
                "he:output_label": OUTPUT[s.output_kind], "code:output": s.expected_output}
    if s.kind == "limits":
        for n, (head, text) in enumerate(zip(CARDS, [s.expected, s.limitation, s.use_case, s.developer_duty]), 1):
            out |= {f"he:card{n}head": head, f"he:card{n}text": text}
    return out


def expected_arrows(s: Slide) -> set[str]:
    """The arrows of a flow. Without them the diagram says something else."""
    if not s.branch:
        return {f"deco:arrow{n}" for n in range(1, len(s.steps))}
    names = {f"arrow{n}" for n in range(1, len(s.steps))} | {"to_option1", "to_option2"}
    names |= {"join1", "join2"} if s.branch.then else {"back1", "back2", "back3"}
    return {f"deco:{n}" for n in names}


def _same(name: str, written: str, wanted: str) -> bool:
    if name.startswith("code:"):        # in code and output, indentation and line breaks matter too
        return plain_keep(written).rstrip() == wanted.rstrip()
    return " ".join(plain(written).split()) == " ".join(plain(wanted).split())


def _check_content(slide, spec: Slide, numbers, sources, used, brief) -> list[Issue]:
    """Compare every text on the saved slide with the outline: changed text, a deleted shape, an added shape."""
    issues = []

    def add(code, message):
        issues.append(Issue(code=code, slide=spec.id, message=message))

    shapes = {s.name: s for s in slide.shapes}
    if len(shapes) != len(slide.shapes):
        add("unexpected_shape", "יש שתי צורות עם אותו שם")
    wanted = expected_texts(spec, numbers, brief)
    for name, text in wanted.items():
        if name not in shapes or not shapes[name].has_text_frame:
            add("missing_shape", f"הצורה {name} חסרה בקובץ")
        elif not _same(name, shapes[name].text_frame.text, text):
            code = {"he:title": "title_mismatch", "code:main": "code_mismatch"}.get(name, "text_mismatch")
            add(code, f"הטקסט ב-{name} שונה מה-outline")
    for name in sorted(expected_arrows(spec) - set(shapes)):
        add("missing_shape", f"החץ {name} חסר בקובץ")
    for name, shape in shapes.items():
        if shape.has_text_frame and shape.text_frame.text.strip() and name not in wanted:
            add("unexpected_shape", f"בצורה {name} יש טקסט שלא מופיע ב-outline")

    if spec.kind == "sources":
        rows = [SOURCE_HEADERS] + [[s["id"], s["title"], s["type"]] for s in sources.values() if s["id"] in used]
    else:
        rows = [spec.table.headers, *spec.table.rows] if spec.kind == "comparison" else None
    table = shapes.get("table:main")
    if rows is None:
        return issues
    if table is None or not table.has_table:
        add("missing_shape", "הטבלה חסרה בקובץ")
        return issues
    written = [[c.text_frame.text for c in row.cells] for row in table.table.rows]
    if [len(r) for r in written] != [len(r) for r in rows]:
        add("table_mismatch", "מספר השורות או העמודות בטבלה שונה מהצפוי")
        return issues
    for r, (have, want) in enumerate(zip(written, rows)):
        for c, (a, b) in enumerate(zip(have, want)):
            if not _same("he:cell", a, b):
                add("table_mismatch", f"התא בשורה {r + 1} ובעמודה {c + 1} שונה מהצפוי")
    if spec.kind == "sources":
        for row, cells in zip(rows[1:], list(table.table.rows)[1:]):
            links = {r.hyperlink.address for p in cells.cells[1].text_frame.paragraphs for r in p.runs if r.text}
            if links != {sources[row[0]]["url"] or None}:
                add("link_mismatch", f"הקישור של {row[0]} שונה מ-sources.json")
    return issues


def check_deck(path: Path, outline: Outline, sources: dict[str, dict], brief: dict) -> list[Issue]:
    issues: list[Issue] = []

    def add(code, slide, message):
        issues.append(Issue(code=code, slide=slide, message=message))

    if not path.is_file() or path.stat().st_size == 0:
        return [Issue(code="file_missing", message="קובץ ה-PPTX לא נוצר")]
    try:
        prs = Presentation(str(path))
    except Exception as error:
        return [Issue(code="cannot_open", message=f"הקובץ לא נפתח מחדש: {error}")]

    # match with the outline
    if len(prs.slides) != len(outline.slides):
        add("slide_count", None, f"בקובץ {len(prs.slides)} שקופיות, ב-outline {len(outline.slides)}")
    numbers = {s.id: n for n, s in enumerate(outline.slides, 1)}
    used = {i for s in outline.slides for i in s.sources}
    for slide, spec in zip(prs.slides, outline.slides):
        if slide.name != spec.id:
            add("slide_order", spec.id, f"במקום הזה בקובץ נמצאת השקופית {slide.name}")
            continue
        issues += _check_content(slide, spec, numbers, sources, used, brief)
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        if plain(notes) != plain(spec.notes):
            add("notes_mismatch", spec.id, "הערות המרצה בקובץ שונות מה-outline")
        if any(s.is_placeholder for s in slide.shapes):
            add("empty_placeholder", spec.id, "נשאר placeholder של תבנית")
        issues += _check_layout(slide, spec.id, prs.slide_width, prs.slide_height)
    return issues


def _check_layout(slide, sid, page_w, page_h) -> list[Issue]:
    issues = []

    def add(code, message):
        issues.append(Issue(code=code, slide=sid, message=message))

    for shape in slide.shapes:
        if shape.left < 0 or shape.top < 0 or shape.left + shape.width > page_w or shape.top + shape.height > page_h:
            add("out_of_bounds", f"הצורה {shape.name} חורגת מגבולות השקופית")
        role = shape.name.split(":")[0]
        floor = MIN_SIZE["title"] if shape.name == "he:title" else MIN_SIZE.get(role, MIN_SIZE["he"])
        for para, name in _paragraphs(shape):
            runs = [r for r in para.runs if r.text]
            if not runs:
                continue
            rtl = para._p.pPr.get("rtl") if para._p.pPr is not None else None
            if HEBREW.search(para.text) and (rtl != "1" or para.alignment not in (PP_ALIGN.RIGHT, PP_ALIGN.CENTER)):
                add("not_rtl", f"טקסט עברי בצורה {name} לא מוגדר RTL ומיושר לימין")
            if name.startswith("code:"):
                if rtl != "0" or para.alignment != PP_ALIGN.LEFT:
                    add("code_not_ltr", f"קוד בצורה {name} לא מוגדר LTR")
                if any(r.font.name != CODE_FONT for r in runs):
                    add("code_font", f"קוד בצורה {name} לא בגופן {CODE_FONT}")
            if any(r.font.size is None or r.font.size < Pt(floor) for r in runs):
                add("font_too_small", f"גופן קטן מ-{floor} בצורה {name}")
        # Overflow: an estimate from font measurements. The check in PowerPoint itself is in render.py.
        if shape.has_text_frame and shape.text_frame.text:
            f = shape.text_frame
            room_w = (shape.width - f.margin_left - f.margin_right) / 12700
            room_h = (shape.height - f.margin_top - f.margin_bottom) / 12700
            need = _text_height(f.paragraphs, room_w)
            if need > room_h * 1.03:
                add("text_overflow", f"הטקסט ב-{shape.name} צריך {need:.0f} נקודות גובה ויש {room_h:.0f}. לקצר")
        if getattr(shape, "has_table", False) and shape.has_table:
            table = shape.table
            total = 0.0
            for row in table.rows:
                heights = [_text_height(c.text_frame.paragraphs, (col.width - c.margin_left - c.margin_right) / 12700)
                           + (c.margin_top + c.margin_bottom) / 12700 for c, col in zip(row.cells, table.columns)]
                total += max(row.height / 12700, *heights)
            room = shape.height / 12700
            if total > room * 1.08:
                add("text_overflow", f"הטבלה צריכה {total:.0f} נקודות גובה ויש {room:.0f}. לקצר תאים")
    return issues
