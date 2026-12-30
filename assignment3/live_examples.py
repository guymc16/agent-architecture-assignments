"""Run the deck examples that need a real model. Optional; costs a few model calls.

The deck marks their output as illustrative, because a model answer can change. This shows that the code runs.
Results go to submission/live_examples.json. The deck does not change.
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import config
from examples import run_slide
from schema import load_outline


def main() -> int:
    outline = load_outline(config.SUBMISSION / "outline.json")
    env = {"OPENAI_API_KEY": os.environ["OPENAI_API_KEY"], "OPENAI_MODEL": config.MODEL_NAME}
    slides = [s for s in outline.slides if s.code and not s.runs_locally]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda s: run_slide(s, outline.by_id(), env, timeout=180, network=True), slides))
    rows = [{"slide": s.id, "title": s.title, "model": env["OPENAI_MODEL"], "ran": ok, "real_output": output,
             "output_on_slide": s.expected_output} for s, (ok, output) in zip(slides, results)]
    path = config.SUBMISSION / "live_examples.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return int(not all(r["ran"] for r in rows))


if __name__ == "__main__":
    sys.exit(main())
