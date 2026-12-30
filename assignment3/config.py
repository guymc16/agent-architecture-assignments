"""Settings: models, limits and paths. Values come from .env, so no key is ever written in code."""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT / "workspace"      # the agent sees this folder as /
RUNS = WORKSPACE / "runs"
SUBMISSION = ROOT / "submission"
SKILL_FILE = WORKSPACE / "skills" / "four-levels-he-deck" / "SKILL.md"

# Windows uses a legacy code page when output goes to a file or a pipe, and Hebrew becomes unreadable.
# Jupyter replaces stdout with an object that has no reconfigure.
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8")

# override=False: a key that is already set in the environment wins (as in Lecture 5)
load_dotenv(ROOT / ".env", override=False)

MODEL_NAME = os.getenv("OPENAI_MODEL", "gpt-5.4")
REVIEW_MODEL_NAME = os.getenv("REVIEW_MODEL", "gpt-5.4")

# Run limits. Python enforces them, not the model.
MAX_REPAIR_ROUNDS = 2                                           # after the first build, as the assignment requires
MAX_VALIDATIONS = 5                                             # validate_outline calls per round
MODEL_CALLS_PER_ROUND = int(os.getenv("MODEL_CALLS_PER_ROUND", "30"))
MODEL_CALLS_TOTAL = int(os.getenv("MODEL_CALLS_TOTAL", "60"))   # whole run, reviewer calls not included
MAX_MINUTES = int(os.getenv("MAX_MINUTES", "25"))               # checked before every round and every model call
REQUEST_TIMEOUT = 240                                           # seconds for one model call
