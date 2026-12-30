"""Keep every path inside the workspace.

FilesystemBackend only restricts the built-in file tools of Deep Agents. Our own Python tools run with
the permissions of the process, so they have to check paths themselves.
"""

import re
from pathlib import Path


class PathError(ValueError):
    pass


def resolve_inside(workspace: Path, virtual: str) -> Path:
    """Turn a path as the agent sees it (/runs/x/outline.json) into a real path inside the workspace."""
    if not virtual or "\\" in virtual or ":" in virtual or "~" in virtual or "\0" in virtual:
        raise PathError(f"נתיב לא חוקי: {virtual!r}")
    if virtual.startswith("//"):
        raise PathError(f"נתיב רשת אסור: {virtual!r}")
    if ".." in virtual.split("/"):
        raise PathError(f"אסור לצאת מתיקיית העבודה: {virtual!r}")
    root = workspace.resolve()
    path = (root / virtual.lstrip("/")).resolve()   # resolve() also follows symlinks
    if not path.is_relative_to(root):
        raise PathError(f"הנתיב מחוץ לתיקיית העבודה: {virtual!r}")
    return path


def check_output_name(name: str) -> str:
    """A bare file name: no folders, no absolute path, no reserved Windows names."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,60}\.pptx", name or ""):
        raise PathError(f"output_name חייב להיות שם קובץ pptx בלבד: {name!r}")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)\.pptx", name):
        raise PathError(f"שם שמור במערכת: {name!r}")
    return name
