"""The full process with the agent. Needs OPENAI_API_KEY and costs money.

Usage:
    uv run python run_agent.py                                             a new run from the brief
    uv run python run_agent.py --base run_X --comments workspace/comments/final_1.md
                                                                           the agent repairs an existing run by a file of comments
    uv run python run_agent.py --publish 1_create=run_X 2_comments=run_Y
                                                                           copy runs to submission, without a model
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

import config
from pipeline import run_pipeline, skill_evidence


def publish(runs: dict[str, str]) -> None:
    """Copy the trace and reports of each run to submission/runs. The last run in the list gives the final deck.

    A folder that already exists is never replaced, so an old log cannot be overwritten by mistake.
    """
    summaries = {label: json.loads((config.RUNS / run / "summary.json").read_text(encoding="utf-8"))
                 for label, run in runs.items()}
    last = list(runs)[-1]
    if summaries[last]["status"] != "passed":
        sys.exit("הריצה האחרונה לא הסתיימה ב-passed, ולכן לא הועתק כלום")
    taken = [label for label in runs if (config.SUBMISSION / "runs" / label).exists()]
    if taken:
        sys.exit(f"כבר יש ב-submission/runs תיקיות בשם {', '.join(taken)}. בוחרים שם אחר, ולא דורסים יומן קיים")
    for label, run in runs.items():
        source, target = config.RUNS / run, config.SUBMISSION / "runs" / label
        target.mkdir(parents=True)
        for name in ("trace.jsonl", "summary.json"):
            shutil.copyfile(source / name, target / name)
        for folder in sorted(source.glob("round_*")):
            shutil.copyfile(folder / "report.json", target / f"{folder.name}.json")
            if (folder / "outline.json").exists():
                shutil.copyfile(folder / "outline.json", target / f"{folder.name}_outline.json")
        (target / "skill_evidence.json").write_text(
            json.dumps(skill_evidence(source), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    final = config.RUNS / runs[last] / f"round_{summaries[last]['final_round']}"
    for name in ("deck.pptx", "deck.pdf", "outline.json"):
        if (final / name).exists():
            shutil.copyfile(final / name, config.SUBMISSION / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base")
    parser.add_argument("--comments", type=Path)
    parser.add_argument("--publish", nargs="+", metavar="LABEL=RUN")
    args = parser.parse_args()
    if args.publish:
        publish(dict(item.split("=") for item in args.publish))
        sys.exit()
    comments = args.comments.read_text(encoding="utf-8") if args.comments else ""
    summary = run_pipeline(base_run=args.base, comments=comments)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    sys.exit(summary["status"] != "passed")
