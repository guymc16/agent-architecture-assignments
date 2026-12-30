"""Three deliberate failures on copies of the submitted outline. No model.

Each case: break something, record what the check found, repair it, check again.
The report goes to submission/failure_demos.json. The submitted outline does not change.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

import config
from agent_tools import build_from_spec, issue_dicts
from checks import check_deck, check_outline
from builder import build_presentation
from schema import load_outline, load_sources, save_outline


def run_demos(save: bool = True) -> list[dict]:
    sources = load_sources(config.WORKSPACE)
    brief = json.loads((config.WORKSPACE / "brief.json").read_text(encoding="utf-8"))
    good = load_outline(config.SUBMISSION / "outline.json")
    folder = config.RUNS / datetime.now().strftime("demo_%Y%m%d_%H%M%S_%f")
    folder.mkdir(parents=True)

    def spec(name, outline) -> str:
        save_outline(outline, folder / name)
        return f"/runs/{folder.name}/{name}"

    def build(spec_path, name, where) -> dict:
        return build_from_spec(spec_path, name, config.WORKSPACE, folder / where, sources, brief)

    results = []

    # 1. Missing level: remove every slide of level 3
    broken = good.model_copy(update={"slides": [s for s in good.slides if s.level != 3]})
    found = build(spec("missing_level.json", broken), "deck.pptx", "missing_level")
    fixed = build(spec("restored.json", good), "deck.pptx", "restored")
    results.append({
        "case": "רמה חסרה", "change": "מחקנו מה-outline את כל שקופיות רמה 3",
        "detected": found["checks"], "deck_created": (folder / "missing_level" / "deck.pptx").exists(),
        "handling": "build_deck סירב לבנות. החזרנו את שקופיות הרמה ובנינו שוב", "after": fixed["status"],
        "slides_after": fixed["slide_count"]})

    # 2. Output path outside the workspace: several escape attempts
    ok_spec = f"/runs/{folder.name}/restored.json"
    before = {p for p in config.ROOT.parent.glob("*")}
    attempts = []
    for name in ("../../../escaped.pptx", "C:/Users/Public/escaped.pptx", "/escaped.pptx", "..\\escaped.pptx"):
        attempts.append({"output_name": name, "checks": build(ok_spec, name, "escape")["checks"]})
    for path in ("/../../.env", "/runs/../../../secrets.json", "C:/Windows/win.ini"):
        attempts.append({"spec_path": path, "checks": build(path, "deck.pptx", "escape")["checks"]})
    legal = build(ok_spec, "legal-name.pptx", "legal")
    results.append({
        "case": "נתיב מחוץ לתיקיית העבודה", "change": "ביקשנו לכתוב ולקרוא מחוץ ל-workspace בשבע דרכים",
        "detected": attempts, "all_rejected": all(a["checks"][0]["code"] == "path_rejected" for a in attempts),
        "files_created_outside": sorted(p.name for p in set(config.ROOT.parent.glob("*")) - before),
        "handling": "הכלי דחה כל ניסיון לפני קריאה או כתיבה. עם שם קובץ רגיל הבנייה עברה", "after": legal["status"]})

    # 3. Layout limit: text longer than its card. The spec is valid; only the check of the built file finds it
    long = good.model_copy(deep=True)
    card = next(s for s in long.slides if s.kind == "limits")
    original, card.limitation = card.limitation, "\n".join(["עוד מגבלה קצרה."] * 9)
    outline_issues = check_outline(long, sources, run_code=False)      # empty: the spec itself is fine
    target = build_presentation(long, sources, brief, folder / "overflow" / "deck.pptx")
    found = check_deck(target, long, sources, brief)
    card.limitation = original
    fixed = build(spec("shortened.json", long), "deck.pptx", "shortened")
    results.append({
        "case": "שקופית שלא עומדת באילוץ פריסה", "change": f"הארכנו את כרטיס המגבלה ב-{card.id} לתשע שורות",
        "outline_issues": issue_dicts(outline_issues), "detected": issue_dicts(found),
        "handling": "קיצרנו את הטקסט ובנינו שוב. הגופן לא הוקטן", "after": fixed["status"]})

    if save:
        path = Path(config.SUBMISSION / "failure_demos.json")
        path.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return results


if __name__ == "__main__":
    demos = run_demos()
    for d in demos:
        first = d["detected"][0]
        print(f"{d['case']}: {(first.get('checks') or [first])[0]['message']} | אחרי הטיפול: {d['after']}")
    sys.exit(any(d["after"] != "passed" for d in demos))
