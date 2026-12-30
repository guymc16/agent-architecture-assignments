"""Run the code examples of the deck.

A model wrote this code, so there are three barriers:
1. guard checks the code before it runs: allowed imports only, and only environ from os.
2. The code runs in a separate process, in a temporary folder, with a time limit and without API keys.
3. An audit hook inside that process blocks writes outside the temporary folder, reads outside it and
   the Python installation, starting processes, and network connections.
This is not an operating system sandbox: hostile code that runs native code can get around an audit hook.
"""

import ast
import os
import subprocess
import sys
import tempfile

from pyflakes.checker import Checker
from pyflakes.messages import UndefinedName, UnusedImport

from schema import Slide

ALLOWED_IMPORTS = {"typing", "typing_extensions", "operator", "json", "pathlib", "pydantic", "os", "uuid",
                   "langchain", "langchain_core", "langchain_openai", "langgraph", "deepagents"}
FORBIDDEN_NAMES = {"open", "exec", "eval", "compile", "__import__", "input", "globals", "breakpoint"}
FORBIDDEN_ATTRS = {"system", "popen", "remove", "unlink", "rmdir", "rmtree", "kill", "startfile", "rename", "replace"}
MARK = "---slide-output---"

# Runs before the slide code. An audit hook cannot be removed once added.
AUDIT = """
def _install(network):
    import os, sys
    real = lambda p: os.path.normcase(os.path.realpath(os.fsdecode(p)))
    home = real(os.getcwd())
    python = [real(p) for p in (sys.prefix, sys.base_prefix)]
    inside = lambda p, roots: any(p == r or p.startswith(r + os.sep) for r in roots)
    writes = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
    changes = {"os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.chmod", "os.link", "os.symlink", "os.truncate", "os.utime"}
    banned = ("subprocess.", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.fork", "os.startfile", "os.kill")
    def hook(event, args):
        if event.startswith(banned):
            raise PermissionError("blocked: " + event)
        if event == "socket.connect" and not network and args[1][0] not in ("127.0.0.1", "::1"):
            raise PermissionError("blocked: network")
        if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
            mode, flags = args[1] or "", args[2] or 0
            write = any(c in mode for c in "wax+") or bool(flags & writes)
            if real(args[0]) != real(os.devnull) and not inside(real(args[0]), [home] if write else [home, *python]):
                raise PermissionError("blocked: open outside the folder")
        elif event in ("os.listdir", "os.scandir"):
            if not isinstance(args[0], int) and not inside(real(args[0] or "."), [home, *python]):
                raise PermissionError("blocked: list outside the folder")
        elif event in changes:
            paths = args[:2] if event in ("os.rename", "os.link", "os.symlink") else args[:1]
            if any(isinstance(p, (str, bytes, os.PathLike)) and not inside(real(p), [home]) for p in paths):
                raise PermissionError("blocked: change outside the folder")
    sys.addaudithook(hook)
_install({network})
del _install
"""
TIMEOUT = 60


def chain(slide: Slide, by_id: dict[str, Slide]) -> list[Slide]:
    """The slide and everything it depends on, in order. Raises ValueError on an invalid dependency."""
    ordered: list[Slide] = []

    def visit(s: Slide):
        for dep in s.depends_on:
            if dep not in by_id or dep >= s.id or not by_id[dep].code:
                raise ValueError(f"{s.id} תלויה ב-{dep}, שאינה שקופית קוד קודמת")
            visit(by_id[dep])
        if s not in ordered:
            ordered.append(s)

    visit(slide)
    return ordered


def guard(code: str) -> str | None:
    """Return the reason to refuse, or None if the code may run."""
    for node in ast.walk(ast.parse(code)):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for name in names:
            if name.split(".")[0] not in ALLOWED_IMPORTS:
                return f"import לא מותר: {name}"
        if isinstance(node, ast.ImportFrom) and node.module == "os" and any(a.name != "environ" for a in node.names):
            return "מהמודול os מותר רק environ"
        if isinstance(node, ast.Import) and any(a.name.startswith("os") and (a.name != "os" or a.asname) for a in node.names):
            return "import os מותר רק בשם os"
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os" and node.attr != "environ":
            return f"מהמודול os מותר רק environ, ולא {node.attr}"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return f"גישה לשם פנימי: {node.attr}"
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            return f"שם לא מותר: {node.id}"
        if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRS:
            return f"פעולה לא מותרת: {node.attr}"
    return None


def unused_imports(code: str) -> list[str]:
    return [str(m.message_args[0]) for m in Checker(ast.parse(code)).messages if isinstance(m, UnusedImport)]


def undefined_names(code: str) -> list[str]:
    return sorted({m.message_args[0] for m in Checker(ast.parse(code)).messages if isinstance(m, UndefinedName)})


def run_slide(slide: Slide, by_id: dict[str, Slide], extra_env: dict | None = None,
              timeout: int = TIMEOUT, network: bool = False) -> tuple[bool, str]:
    """Run a code slide after its dependencies and return (succeeded, what the slide itself printed).

    network=True only in live_examples.py, where the code calls a real model.
    """
    *deps, last = chain(slide, by_id)
    source = "\n\n".join([d.code for d in deps] + [f"print({MARK!r})", last.code])
    reason = guard(source)
    if reason:
        return False, reason
    keep = ("SYSTEMROOT", "PATH")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env |= {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1",
            "LANGSMITH_TRACING": "false"} | (extra_env or {})
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        env |= dict.fromkeys(("TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE"), folder)
        program = AUDIT.replace("{network}", str(network)) + source
        try:
            done = subprocess.run([sys.executable, "-W", "ignore", "-c", program], cwd=folder, env=env,
                                  capture_output=True, text=True, encoding="utf-8", timeout=timeout)
        except subprocess.TimeoutExpired:
            return False, f"חריגה מ-{timeout} שניות"
    if done.returncode:
        return False, (done.stderr.strip().splitlines() or ["שגיאה לא ידועה"])[-1]
    return True, done.stdout.split(MARK, 1)[-1].strip()
