"""Render with PowerPoint: export PDF and images, and measure real text overflow.

Needs Windows with PowerPoint. Elsewhere available() returns False and the step is recorded as skipped, not as passed.
Manual use: python render.py submission/deck.pptx --pdf submission/deck.pdf --images render/
"""

import argparse
import sys
from pathlib import Path

from schema import Issue


def available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "PowerPoint.Application"))
        import win32com.client  # noqa: F401  (only checks that pywin32 is installed)
        return True
    except (ImportError, OSError):
        return False


def _too_wide(text, room: float) -> bool:
    """PowerPoint counts the trailing space of a wrapped line. It is invisible, so subtract it."""
    if text.BoundWidth <= room + 3:
        return False
    return any(line.BoundWidth - (0.3 * line.Font.Size if line.Text.endswith(" ") else 0) > room + 3
               for line in text.Lines())


def render(pptx: Path, pdf: Path | None = None, images: Path | None = None) -> list[Issue]:
    """Export, and return issues based on the height and width PowerPoint measured for each text box."""
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    app = win32com.client.DispatchEx("PowerPoint.Application")
    already_open = app.Presentations.Count      # do not quit a PowerPoint the user has open
    issues = []
    deck = None
    try:
        deck = app.Presentations.Open(str(Path(pptx).resolve()), ReadOnly=True, Untitled=False, WithWindow=False)
        for slide in deck.Slides:
            sid = slide.Name
            for shape in slide.Shapes:
                if shape.HasTable:
                    if shape.Top + shape.Height > 6.98 * 72:
                        issues.append(Issue(code="text_overflow", slide=sid,
                                            message="הטבלה גבוהה מדי ונכנסת לשורת המקורות. לקצר תאים"))
                elif shape.HasTextFrame and shape.TextFrame.HasText:
                    text, frame = shape.TextFrame.TextRange, shape.TextFrame
                    room = shape.Height - frame.MarginTop - frame.MarginBottom
                    if text.BoundHeight > room + 3:
                        issues.append(Issue(code="text_overflow", slide=sid, message=(
                            f"ב-PowerPoint הטקסט ב-{shape.Name} גבוה {text.BoundHeight:.0f} נקודות ויש {room:.0f}. לקצר")))
                    elif _too_wide(text, shape.Width - frame.MarginLeft - frame.MarginRight):
                        issues.append(Issue(code="text_overflow", slide=sid, message=(
                            f"ב-PowerPoint יש ב-{shape.Name} שורה רחבה מהתיבה. לקצר או לפצל אותה")))
            if images:
                images.mkdir(parents=True, exist_ok=True)
                slide.Export(str((images / f"{slide.SlideIndex:02d}.png").resolve()), "PNG", 1280, 720)
        if pdf:
            deck.SaveAs(str(Path(pdf).resolve()), 32)       # 32 = ppSaveAsPDF
    finally:
        if deck is not None:
            deck.Close()
        if already_open == 0 and app.Presentations.Count == 0:
            app.Quit()
        pythoncom.CoUninitialize()
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx", type=Path)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--images", type=Path)
    args = parser.parse_args()
    if not available():
        sys.exit("PowerPoint לא זמין במחשב הזה")
    found = render(args.pptx, args.pdf, args.images)
    print("\n".join(f"{i.slide}: {i.message}" for i in found) or "לא נמצאה גלישת טקסט")
