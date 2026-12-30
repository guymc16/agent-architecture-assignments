"""Local build and check from an existing outline, without a model and without an API key.

Usage:
    uv run python build_local.py                 rebuild from submission/outline.json and compare with the submitted deck
    uv run python build_local.py --check-only    only check submission/deck.pptx
    uv run python build_local.py --render        also export PDF and images (Windows with PowerPoint)
"""

import argparse
import json
import shutil
import sys
from datetime import datetime

from pptx import Presentation

import config
import render
from agent_tools import build_from_spec
from checks import check_deck, check_outline
from schema import load_outline, load_sources


def deck_content(path) -> dict[str, tuple]:
    """For each slide: the full XML (text, tables, shapes, arrows, position, style), the links and the notes.

    The files themselves are not compared, because a zip stores save times.
    """
    return {slide.name: (slide.part.blob, sorted(r.target_ref for r in slide.part.rels.values() if r.is_external),
                         slide.notes_slide.notes_text_frame.text) for slide in Presentation(str(path)).slides}


def show(title: str, issues: list) -> None:
    print(f"{title}: {'עבר' if not issues else f'{len(issues)} ליקויים'}")
    for i in issues:
        print(f"  [{i.code}] {i.slide or '-'}: {i.message}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    sources = load_sources(config.WORKSPACE)
    brief = json.loads((config.WORKSPACE / "brief.json").read_text(encoding="utf-8"))
    spec, submitted = config.SUBMISSION / "outline.json", config.SUBMISSION / "deck.pptx"
    outline = load_outline(spec)

    issues = check_outline(outline, sources)
    show("בדיקת ה-outline שהוגש (כולל הרצת הדוגמאות המקומיות)", issues)
    deck_issues = check_deck(submitted, outline, sources, brief)
    show("בדיקת ה-PPTX שהוגש", deck_issues)
    if args.check_only:
        return bool(issues or deck_issues)

    folder = config.RUNS / datetime.now().strftime("local_%Y%m%d_%H%M%S")
    folder.mkdir(parents=True)
    shutil.copyfile(spec, folder / "spec.json")
    result = build_from_spec(f"/runs/{folder.name}/spec.json", "deck.pptx", config.WORKSPACE, folder, sources, brief)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] != "passed":
        return 1
    new, old = deck_content(folder / "deck.pptx"), deck_content(submitted)
    different = [k for k in new | old if new.get(k) != old.get(k)]
    print("התוכן והפריסה זהים למצגת שהוגשה:", "כן" if not different else f"לא, שונות: {', '.join(different)}")
    if args.render:
        if not render.available():
            print("רינדור: דולג, PowerPoint לא זמין")
        else:
            show("רינדור ב-PowerPoint", render.render(folder / "deck.pptx", folder / "deck.pdf", folder / "slides"))
    return int(bool(different))


if __name__ == "__main__":
    sys.exit(main())
