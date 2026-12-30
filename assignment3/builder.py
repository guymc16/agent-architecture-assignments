"""Build one complete PowerPoint file from an outline.

Based on slide_kit.py from Lab 4 (Ed Donner, github.com/ed-donner/agents, MIT license; see THIRD_PARTY.md).
Kept: python-pptx, the blank layout (6) and the idea of a helper for text boxes.
Changed: one Presentation for the whole deck and one save at the end, a template for each kind of slide,
Hebrew RTL, code LTR and syntax colors.

The name of each shape states its role (he: Hebrew, code: code, deco: decoration), and the checks rely on it.
"""

import re
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt
from pygments import lex
from pygments.lexers import PythonLexer
from pygments.token import Comment, Keyword, Name, Number, String

import textfit
from schema import LEVELS, Outline, Slide, plain

HE_FONT, CODE_FONT = "Arial", "Consolas"
WIDTH, HEIGHT = 13.333, 7.5
LEFT, RIGHT = 0.6, 12.733          # content margins
FULL = RIGHT - LEFT
TOP, BOTTOM = 1.85, 6.8            # content area below the title

# Fixed sizes. Text that does not fit is shortened; the font never goes below the minimum.
TITLE, BODY, CARD, TABLE, CODE, FOOTER = 30, 20, 18, 15, 14, 11
MIN_SIZE = {"title": 28, "he": 14, "code": 14, "footer": 11}

INK, MUTED, WHITE = "1B2733", "55636F", "FFFFFF"
PANEL, LINE = "F2F5F7", "D5DCE1"
# One color per level, the same in the whole deck
COLORS = {0: "3A4A58", 1: "0F766E", 2: "1D4ED8", 3: "7E22CE", 4: "B93A0B"}
TINTS = {0: "E9EDF0", 1: "DDF1EE", 2: "E0E8FC", 3: "F0E4FB", 4: "FBE7DE"}

LRM = "\u200e"
# "ה-Skill": a non-breaking hyphen, so the prefix letter is not left alone at the end of a line
PREFIX = re.compile(r"(?<=[א-ת])-(?=[`@A-Za-z])")
# English inside Hebrew: one or more words, including @tool, lab1, invoke() and "Lab 2: LangGraph".
# A final period is left out, because it belongs to the Hebrew sentence.
_REST = r"(?:[A-Za-z0-9_./+-]*[A-Za-z0-9_+])?(?:\(\))?"
LATIN = re.compile(rf"(@?[A-Za-z]{_REST}(?:[ ,:&]+[A-Za-z0-9]{_REST})*)")


def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


# ---------- text ----------

def _font(run, size, color, bold=False, family=HE_FONT, lang="he-IL"):
    run.font.size, run.font.bold, run.font.name = Pt(size), bold, family
    run.font.color.rgb = rgb(color)
    props = run._r.get_or_add_rPr()
    props.set("lang", lang)
    # python-pptx sets only the Latin font. For Hebrew, PowerPoint reads the "cs" element.
    cs = props.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}cs", {"typeface": family})
    props.find("{http://schemas.openxmlformats.org/drawingml/2006/main}latin").addnext(cs)


def _direction(para, rtl: bool, align):
    props = para._p.get_or_add_pPr()
    props.set("rtl", "1" if rtl else "0")
    para.alignment = align


def write_hebrew(para, text, size, color=INK, bold=False, align=PP_ALIGN.RIGHT):
    """A Hebrew paragraph. Text between backticks gets the code font.

    Each English part is a separate run with lang=en-US and an LRM on both sides. Without this, PowerPoint
    shows lab1 as 1lab, reverses the word order and moves signs such as @ and brackets to the wrong side.
    """
    _direction(para, True, align)

    def add(value, family, lang):
        run = para.add_run()
        run.text = value
        _font(run, size, color, bold, family, lang)

    for i, part in enumerate(PREFIX.sub("\u2011", text).split("`")):
        if i % 2 and part:
            add(LRM + part + LRM, CODE_FONT, "en-US")
            continue
        for j, piece in enumerate(LATIN.split(part)):
            if piece and j % 2:
                add(LRM + piece + LRM, HE_FONT, "en-US")
            elif piece:
                add(piece, HE_FONT, "he-IL")


def _box(slide, name, x, y, w, h, fill=None, line=None, shape=None, anchor=MSO_ANCHOR.TOP, pad=0.0):
    if fill or line or shape:
        box = slide.shapes.add_shape(shape or MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        box.shadow.inherit = False
        if fill:
            box.fill.solid()
            box.fill.fore_color.rgb = rgb(fill)
        else:
            box.fill.background()
        if line:
            box.line.color.rgb, box.line.width = rgb(line), Pt(1)
        else:
            box.line.fill.background()
    else:
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    box.name = name
    frame = box.text_frame
    frame.word_wrap, frame.vertical_anchor = True, anchor
    frame.margin_left = frame.margin_right = Inches(pad)
    frame.margin_top = frame.margin_bottom = Inches(pad / 2)
    return box


def hebrew(slide, name, x, y, w, h, text, size, color=INK, bold=False, align=PP_ALIGN.RIGHT, **box):
    shape = _box(slide, f"he:{name}", x, y, w, h, **box)
    write_hebrew(shape.text_frame.paragraphs[0], text, size, color, bold, align)
    return shape


def bullets(slide, items, x, y, w, h, color, size=BODY, gap=12):
    """All the bullets in one box, with real PowerPoint bullets. Few bullets get wider gaps, up to 24 points more."""
    lines = sum(textfit.count_lines(plain(t), HE_FONT, size, (w - 0.3) * 72) for t in items)
    free = h * 72 - lines * size * textfit.LINE_HEIGHT - len(items) * gap
    if size == BODY and free > 0:
        gap += min(24, 0.7 * free / len(items))
    frame = _box(slide, "he:bullets", x, y, w, h).text_frame
    for i, item in enumerate(items):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        write_hebrew(para, item, size)
        para.space_after = Pt(gap)
        props = para._p.get_or_add_pPr()
        props.set("marL", str(Inches(0.3)))
        props.set("indent", str(-Inches(0.3)))
        ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        tint = props.makeelement(ns + "buClr", {})
        tint.append(tint.makeelement(ns + "srgbClr", {"val": color}))
        props.append(tint)
        props.append(props.makeelement(ns + "buFont", {"typeface": "Arial"}))
        props.append(props.makeelement(ns + "buChar", {"char": "\u2022"}))


SYNTAX = [(Comment, "5F6B75"), (String, "0B6B3A"), (Keyword, "8A1C7C"), (Number, "9A3412"),
          (Name.Decorator, "9A3412"), (Name.Builtin, "1D4ED8")]


def code_block(slide, name, x, y, w, h, text, size=CODE, highlight=True, **box):
    """Code or output: LTR, monospace, one paragraph per line. Leading spaces are kept."""
    shape = _box(slide, f"code:{name}", x, y, w, h, pad=0.15, **box)
    frame = shape.text_frame
    lines = [[]]
    tokens = lex(text, PythonLexer(stripnl=False, ensurenl=False)) if highlight else [(None, text)]
    for kind, value in tokens:
        color = next((c for t, c in SYNTAX if kind is not None and kind in t), INK)
        for i, piece in enumerate(value.split("\n")):
            if i:
                lines.append([])
            if piece:
                lines[-1].append((piece, color))
    for i, pieces in enumerate(lines):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        _direction(para, False, PP_ALIGN.LEFT)
        for piece, color in pieces or [("", INK)]:
            run = para.add_run()
            run.text = piece
            _font(run, size, color, family=CODE_FONT, lang="en-US")
    return shape


# ---------- shared frame ----------

# The small heading above the title on slides that do not belong to a level
SECTIONS = {"objectives": "פתיחה", "architecture": "פתיחה", "comparison": "השוואה ובחירה", "process": "איך נוצרה המצגת",
            "concept": "איך נוצרה המצגת", "summary": "סיכום"}


def section(spec: Slide) -> str | None:
    return f"רמה {spec.level}: {LEVELS[spec.level]}" if spec.level else SECTIONS.get(spec.kind)

def _ladder(slide, level, x=LEFT, y=0.5):
    """Four small bars that show the current level."""
    for n in range(1, 5):
        _box(slide, f"deco:ladder{n}", x, y + (4 - n) * 0.15, 0.55, 0.1,
             fill=COLORS[n] if n == level else LINE)


def _frame(slide, spec: Slide, number: int, total: int):
    color = COLORS[spec.level]
    if section(spec):
        hebrew(slide, "level", 8.2, 0.42, RIGHT - 8.2, 0.36, section(spec), 15, color, True)
    if spec.level:
        _ladder(slide, spec.level)
    hebrew(slide, "title", 1.5, 0.82, RIGHT - 1.5, 0.75, spec.title, TITLE, INK, True, anchor=MSO_ANCHOR.MIDDLE)
    if spec.kind != "sources":
        footer = _box(slide, "footer:sources", 3.0, 7.0, RIGHT - 3.0, 0.3)
        write_hebrew(footer.text_frame.paragraphs[0], "מקורות: " + ", ".join(spec.sources), FOOTER, MUTED)
    page = _box(slide, "footer:page", LEFT, 7.0, 1.5, 0.3)
    _direction(page.text_frame.paragraphs[0], False, PP_ALIGN.LEFT)
    run = page.text_frame.paragraphs[0].add_run()
    run.text = f"{number} / {total}"
    _font(run, FOOTER, MUTED, lang="en-US")


def _flow(slide, steps, y, color, tint, h=0.75):
    """A flow from right to left, the reading direction of the deck, with an arrow between stations."""
    gap = 0.45
    w = min(2.7, (FULL - gap * (len(steps) - 1)) / len(steps))
    x = RIGHT - w
    for i, step in enumerate(steps):
        shape = hebrew(slide, f"step{i + 1}", x, y, w, h, step, 16, INK, True, PP_ALIGN.CENTER,
                       fill=tint, anchor=MSO_ANCHOR.MIDDLE, pad=0.08)
        shape.text_frame.word_wrap = True
        if i < len(steps) - 1:
            _box(slide, f"deco:arrow{i + 1}", x - gap + 0.08, y + h / 2 - 0.11, gap - 0.16, 0.22,
                 fill=color, shape=MSO_SHAPE.LEFT_ARROW)
        x -= w + gap


def _line(slide, name, x1, y1, x2, y2, color, arrow=True):
    line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    line.name = f"deco:{name}"
    line.line.color.rgb, line.line.width = rgb(color), Pt(2.25)
    if arrow:
        props = line.line._get_or_add_ln()
        props.append(props.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd", {"type": "triangle"}))


BRANCH_H = 1.36


def _branch_flow(slide, spec, y, color, tint):
    """A flow that forks after the last station into two options, which then loop back or meet in one station."""
    steps, branch = spec.steps, spec.branch
    gap, split, join = 0.42, 1.35, 0.6 if branch.then else 0
    columns = len(steps) + 1 + bool(branch.then)
    w = min(2.7, (FULL - gap * (len(steps) - 1) - split - join) / columns)
    option_h, step_h = 0.52, 0.62
    rows = [y, y + option_h + 0.15]
    middle = y + option_h + 0.075

    def station(name, x, top, h, text):
        hebrew(slide, name, x, top, w, h, text, 16, INK, True, PP_ALIGN.CENTER,
               fill=tint, anchor=MSO_ANCHOR.MIDDLE, pad=0.08)

    left = {}
    x = RIGHT - w
    for i, step in enumerate(steps):
        left[step] = x
        station(f"step{i + 1}", x, middle - step_h / 2, step_h, step)
        if i < len(steps) - 1:
            _line(slide, f"arrow{i + 1}", x - 0.04, middle, x - gap + 0.04, middle, color)
            x -= w + gap
    fork, x = x, x - split - w
    for i, (option, label) in enumerate(zip(branch.options, branch.labels)):
        center = rows[i] + option_h / 2
        station(f"option{i + 1}", x, rows[i], option_h, option)
        _line(slide, f"to_option{i + 1}", fork - 0.04, middle, x + w + 0.04, center, color)
        hebrew(slide, f"option{i + 1}label", fork - 1.0, y if i == 0 else rows[1] + option_h - 0.3, 0.95, 0.3, label, 14, color, True)
        if branch.then:
            _line(slide, f"join{i + 1}", x - 0.04, center, x - join + 0.04, middle, color)
    if branch.then:
        station("then", x - join - w, middle - step_h / 2, step_h, branch.then)
    if branch.back_to:
        bottom, start, end = y + BRANCH_H - 0.02, x + w / 2, left[branch.back_to] + w / 2
        _line(slide, "back1", start, rows[1] + option_h, start, bottom, color, arrow=False)
        _line(slide, "back2", start, bottom, end, bottom, color, arrow=False)
        _line(slide, "back3", end, bottom, end, middle + step_h / 2 + 0.04, color)


# ---------- templates ----------

def _title(slide, spec, ctx):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = rgb(INK)
    for n in range(1, 5):    # the four levels as steps, level 1 at the bottom
        _box(slide, f"deco:step{n}", LEFT, 5.6 - (n - 1) * 1.05, 1.3 + (4 - n) * 0.75, 0.85, fill=COLORS[n])
    x = 5.4
    hebrew(slide, "title", x, 2.0, RIGHT - x, 1.7, spec.title, 42, WHITE, True, anchor=MSO_ANCHOR.BOTTOM)
    hebrew(slide, "subtitle", x, 3.9, RIGHT - x, 0.9, spec.bullets[0], 22, "C9D3DB")
    hebrew(slide, "course", x, 5.6, RIGHT - x, 0.4, ctx["brief"]["course"], 16, "C9D3DB")
    hebrew(slide, "authors", x, 6.05, RIGHT - x, 0.4, ctx["brief"]["authors"], 16, "C9D3DB")


def _numbered(slide, spec, ctx):
    """Objectives and summary: a numbered row for each bullet, over the full height of the slide."""
    gap = 0.18
    h = min(1.25, (BOTTOM - TOP - gap * (len(spec.bullets) - 1)) / len(spec.bullets))
    for i, text in enumerate(spec.bullets):
        y = TOP + i * (h + gap)
        hebrew(slide, f"num{i + 1}", RIGHT - 0.9, y, 0.9, h, str(i + 1), 26, WHITE, True, PP_ALIGN.CENTER,
               fill=COLORS[0], anchor=MSO_ANCHOR.MIDDLE)
        hebrew(slide, f"item{i + 1}", LEFT, y, FULL - 0.9, h, text, BODY, fill=PANEL, anchor=MSO_ANCHOR.MIDDLE, pad=0.3)


def _architecture(slide, spec, ctx):
    h, gap = 0.88, 0.14
    for n, layer in enumerate(spec.layers, 1):    # level 4 on top, each one rests on the one below
        y = TOP + (4 - n) * (h + gap)
        _box(slide, f"deco:layer{n}", LEFT, y, FULL, h, fill=TINTS[n])
        hebrew(slide, f"layer{n}num", RIGHT - 0.8, y, 0.8, h, str(n), 26, WHITE, True, PP_ALIGN.CENTER,
               fill=COLORS[n], anchor=MSO_ANCHOR.MIDDLE)
        hebrew(slide, f"layer{n}name", 9.1, y, 2.7, h, layer.name, 18, INK, True, anchor=MSO_ANCHOR.MIDDLE)
        hebrew(slide, f"layer{n}role", 3.95, y, 5.0, h, layer.role, 16, INK, anchor=MSO_ANCHOR.MIDDLE)
        code_block(slide, f"layer{n}api", LEFT, y, 3.2, h, layer.api, 14, False, anchor=MSO_ANCHOR.MIDDLE)
    hebrew(slide, "takeaway", LEFT, TOP + 4 * (h + gap) + 0.1, FULL, 0.7, spec.bullets[0], 18, COLORS[0], True,
           anchor=MSO_ANCHOR.MIDDLE)


def _concept(slide, spec, ctx):
    color = COLORS[spec.level]
    api_lines = spec.api.count("\n") + 1 if spec.api else 0
    api_h = api_lines * 0.27 + 0.2 if api_lines else 0
    flow_h = BRANCH_H if spec.branch else 0.9 if spec.steps else 0
    space = 0.18 if spec.branch else 0.3
    y_api = BOTTOM - api_h
    y_flow = (y_api - space if api_h else BOTTOM) - flow_h
    end = y_flow - space + 0.05 if flow_h else (y_api - 0.25 if api_h else BOTTOM)
    bullets(slide, spec.bullets, LEFT, TOP, FULL, end - TOP, color)
    if spec.branch:
        _branch_flow(slide, spec, y_flow, color, TINTS[spec.level])
    elif spec.steps:
        _flow(slide, spec.steps, y_flow, color, TINTS[spec.level], flow_h)
    if spec.api:
        code_block(slide, "api", LEFT, y_api, FULL, api_h, spec.api, 16 if api_lines < 3 else 14, fill=PANEL,
                   anchor=MSO_ANCHOR.MIDDLE)


ORIGIN = {"source": "קוד מהמקור", "adapted": "קוד מותאם מהמקור", "new": "דוגמה חדשה שלנו"}
OUTPUT = {"measured": "תוצאה (נמדדה בהרצה)", "illustrative": "תוצאה צפויה (להמחשה)"}


def _code(slide, spec, ctx):
    color = COLORS[spec.level]
    code_w, x = 7.95, LEFT + 7.95 + 0.3
    w = RIGHT - x
    label = ORIGIN[spec.code_origin]
    if spec.depends_on:
        label += " · ממשיך את שקופית " + ", ".join(str(ctx["number"][d]) for d in spec.depends_on)
    hebrew(slide, "origin", LEFT, TOP - 0.2, code_w, 0.32, label, 14, MUTED)
    h = BOTTOM - TOP - 0.15
    lines = spec.code.split("\n")
    # Short code is shown at 15 or 16 points. Long code stays at the minimum size
    size = next((s for s in (16, 15) if len(lines) * s * 1.2 <= h * 72 - 14
                 and textfit.width(max(lines, key=len), CODE_FONT, s) <= (code_w - 0.35) * 72), CODE)
    code_block(slide, "main", LEFT, TOP + 0.15, code_w, h, spec.code, size, fill=PANEL)
    hebrew(slide, "input_label", x, TOP - 0.2, w, 0.32, "קלט", 14, color, True)
    code_block(slide, "input", x, TOP + 0.15, w, 1.0, spec.code_input, highlight=False, fill=PANEL)
    hebrew(slide, "output_label", x, 3.2, w, 0.32, OUTPUT[spec.output_kind], 14, color, True)
    code_block(slide, "output", x, 3.55, w, 1.2, spec.expected_output, highlight=False, fill=TINTS[spec.level])
    bullets(slide, spec.bullets, x, 4.95, w, BOTTOM - 4.95, color, 16, 8)


CARDS = ["תוצאה צפויה", "מגבלה", "מתי מתאים", "מה נחסך ומה באחריותנו"]


def _limits(slide, spec, ctx):
    """Four full-width rows: a colored heading on the right and its text beside it."""
    gap, head_w = 0.16, 2.5
    h = (BOTTOM - TOP - 3 * gap) / 4
    for i, (head, text) in enumerate(zip(CARDS, [spec.expected, spec.limitation, spec.use_case, spec.developer_duty])):
        y = TOP + i * (h + gap)
        hebrew(slide, f"card{i + 1}head", RIGHT - head_w, y, head_w, h, head, 18, WHITE, True,
               fill=COLORS[spec.level], anchor=MSO_ANCHOR.MIDDLE, pad=0.2)
        hebrew(slide, f"card{i + 1}text", LEFT, y, FULL - head_w, h, text, CARD,
               fill=TINTS[spec.level], anchor=MSO_ANCHOR.MIDDLE, pad=0.25)


def _table(slide, headers, rows, y, col_widths, row_h, size=TABLE, row_colors=None):
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(LEFT), Inches(y), Inches(FULL),
                                   Inches(row_h * (len(rows) + 1)))
    shape.name = "table:main"
    table = shape.table
    props = table._tbl.tblPr
    props.set("rtl", "1")                 # the first column is on the right
    props.set("bandRow", "0")
    for col, part in zip(table.columns, col_widths):
        col.width = Emu(int(Inches(FULL) * part / sum(col_widths)))
    for r, row in enumerate([headers, *rows]):
        table.rows[r].height = Inches(row_h)
        for c, text in enumerate(row):
            cell = table.cell(r, c)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = cell.margin_right = Inches(0.12)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.fill.solid()
            if r == 0:
                cell.fill.fore_color.rgb = rgb(COLORS[0])
                write_hebrew(cell.text_frame.paragraphs[0], text, size, WHITE, True)
            else:
                tint = row_colors[r - 1] if row_colors else 0
                cell.fill.fore_color.rgb = rgb(TINTS[tint] if row_colors else (PANEL if r % 2 else WHITE))
                write_hebrew(cell.text_frame.paragraphs[0], text, size, COLORS[tint] if c == 0 else INK, c == 0)
    return table


def _comparison(slide, spec, ctx):
    rows = spec.table.rows
    by_level = len(rows) == 4 and all(LEVELS[i + 1] in row[0] for i, row in enumerate(rows))
    widths = [1.0] + [1.35] * (len(spec.table.headers) - 1)
    row_h = min(0.8, 4.05 / (len(rows) + 1))
    _table(slide, spec.table.headers, rows, TOP, widths, row_h, row_colors=[1, 2, 3, 4] if by_level else None)
    hebrew(slide, "takeaway", LEFT, 6.05, FULL, 0.7, spec.bullets[0], 18, COLORS[0], True, anchor=MSO_ANCHOR.MIDDLE)


def _process(slide, spec, ctx):
    if spec.branch:
        _branch_flow(slide, spec, TOP + 0.15, COLORS[0], TINTS[0])
    else:
        _flow(slide, spec.steps, TOP + 0.2, COLORS[0], TINTS[0], 0.95)
    bullets(slide, spec.bullets, LEFT, TOP + 1.9, FULL, BOTTOM - TOP - 1.9, COLORS[0])


SOURCE_HEADERS = ["מזהה", "כותרת (קישור)", "סוג"]


def _sources(slide, spec, ctx):
    """The table comes from sources.json, so the model cannot invent an address."""
    used = [s for s in ctx["sources"].values() if s["id"] in ctx["used"]]
    rows = [[s["id"], s["title"], s["type"]] for s in used]
    table = _table(slide, SOURCE_HEADERS, rows, TOP - 0.15, [1.4, 6.0, 1.5],
                   min(0.4, 5.05 / (len(rows) + 1)), size=14)
    for i, source in enumerate(used, 1):
        if source["url"]:
            for run in table.cell(i, 1).text_frame.paragraphs[0].runs:
                run.hyperlink.address = source["url"]


TEMPLATES = {"title": _title, "objectives": _numbered, "architecture": _architecture, "concept": _concept,
             "code": _code, "limits": _limits, "comparison": _comparison, "process": _process,
             "summary": _numbered, "sources": _sources}


def add_slide(prs, spec: Slide, ctx: dict) -> None:
    """Add one slide to an existing Presentation. Creates no file and saves nothing."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    number = ctx["number"][spec.id]
    if spec.kind != "title":
        _frame(slide, spec, number, len(ctx["number"]))
    TEMPLATES[spec.kind](slide, spec, ctx)
    # The slide name links it back to the outline
    slide._element.cSld.set("name", spec.id)
    notes = slide.notes_slide.notes_text_frame
    notes.text = plain(spec.notes)          # the notes have no code font, so remove the backticks
    for para in notes.paragraphs:
        _direction(para, True, PP_ALIGN.RIGHT)


def build_presentation(outline: Outline, sources: dict, brief: dict, target: Path) -> Path:
    """One Presentation, all the slides, one save. Refuses to overwrite an existing file."""
    if target.exists():
        raise FileExistsError(f"{target.name} כבר קיים בתיקיית הסבב")
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(WIDTH), Inches(HEIGHT)
    prs.core_properties.title = outline.slides[0].title
    prs.core_properties.author = brief["authors"]
    prs.core_properties.language = "he-IL"
    ctx = {"brief": brief, "sources": sources, "used": {i for s in outline.slides for i in s.sources},
           "number": {s.id: n for n, s in enumerate(outline.slides, 1)}}
    for spec in outline.slides:
        add_slide(prs, spec, ctx)
    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(target))
    return target
