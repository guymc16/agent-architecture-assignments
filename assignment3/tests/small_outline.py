"""A small example for testing the builder before running an agent. Test material, not the submitted deck."""

from schema import Outline

TOOL = '''from langchain_core.tools import tool

COURSE_DATA = {
    "AI101": {"name": "AI Engineering", "prerequisite": "Python"},
    "DB201": {"name": "Databases", "prerequisite": "SQL"},
}

@tool
def course_lookup(code: str) -> dict:
    """Look up a course in the synthetic catalog."""
    return COURSE_DATA.get(code.upper(), {"error": "Unknown course"})

print(course_lookup.name)
print(course_lookup.invoke({"code": "AI101"}))'''

NOTES = "כאן מסבירים בעל פה את הדוגמה, מזכירים את המגבלה המרכזית שלה, ומקשרים לשקופית הקודמת כדי שיהיה ברור מה השתנה ולמה זה חשוב."


def small_outline() -> Outline:
    base = {"notes": NOTES, "sources": ["lab1"]}
    return Outline.model_validate({"skill_version": "test", "slides": [
        {"id": "s01", "title": "ארבע רמות ההפשטה של LangChain", "level": 0, "kind": "title",
         "bullets": ["בדיקת builder (לא להגשה)"], **base},
        {"id": "s02", "title": "כל רמה נשענת על זו שמתחתיה", "level": 0, "kind": "architecture",
         "bullets": ["רמה גבוהה חוסכת קוד. האחריות על התוצאה נשארת אצלנו."],
         "layers": [{"name": "אבני בניין", "api": "ChatOpenAI, @tool", "role": "הודעות, כלים וקריאות בודדות"},
                    {"name": "תזמור", "api": "StateGraph", "role": "מצב, צמתים וניתוב"},
                    {"name": "סוכן", "api": "create_agent", "role": "לולאת מודל וכלים מוכנה"},
                    {"name": "מסגרת עבודה לסוכן", "api": "create_deep_agent", "role": "תכנון, קבצים ו-Skills"}], **base},
        {"id": "s03", "title": "המודל מבקש, הקוד מפעיל", "level": 1, "kind": "concept",
         "bullets": ["`@tool` הופך פונקציה לכלי עם שם, תיאור וסכמת קלט.",
                     "`llm.bind_tools([course_lookup])` רק מפרסם את הכלי (עדיין לא מריץ אותו).",
                     "התוצאה חוזרת למודל בתור `ToolMessage` עם אותו `tool_call_id`."],
         "steps": ["שאלה", "tool_calls", "הפעלת הכלי", "ToolMessage", "תשובה"],
         "api": 'llm.bind_tools([course_lookup])\nToolMessage(content, tool_call_id=call["id"])', **base},
        {"id": "s04", "title": "כלי הוא פונקציה עם חוזה", "level": 1, "kind": "code", "code": TOOL,
         "code_origin": "adapted", "runs_locally": True, "code_input": '{"code": "AI101"}',
         "expected_output": "course_lookup\n{'name': 'AI Engineering', 'prerequisite': 'Python'}",
         "output_kind": "measured", "bullets": ["הכלי עובד גם בלי מודל, ולכן בודקים אותו קודם."], **base},
        {"id": "s05", "title": "מה מקבלים ומה עדיין עלינו", "level": 1, "kind": "limits",
         "expected": "תשובה בעברית שמבוססת על `prerequisite` מהקטלוג.",
         "limitation": "את הלולאה, הטיפול בשגיאות ותנאי העצירה כותבים לבד.",
         "use_case": "קריאה בודדת, חילוץ שדות או סבב כלי אחד.",
         "developer_duty": "נחסך הפורמט של הספק. ההרשאות, ההיסטוריה והעצירה באחריותנו.", **base},
        {"id": "s06", "title": "השוואה בין ארבע הרמות", "level": 0, "kind": "comparison",
         "bullets": ["בוחרים את הרמה הנמוכה ביותר שמספיקה למשימה."],
         "table": {"headers": ["רמה", "API מרכזי", "מה המפתח מגדיר", "מי מפעיל כלי", "מתי מתאים"], "rows": [
             ["1. אבני בניין", "`ChatOpenAI`, `@tool`", "הודעות והלולאה", "הקוד שלנו", "קריאה בודדת"],
             ["2. תזמור", "`StateGraph`", "מצב, צמתים וניתוב", "צומת בגרף", "זרימה קבועה מראש"],
             ["3. סוכן", "`create_agent`", "מודל, כלים והנחיה", "הלולאה המוכנה", "שאלה עם כלים"],
             ["4. מסגרת עבודה לסוכן", "`create_deep_agent`", "משימה, קבצים ו-Skills", "הסוכן או סוכן משנה", "משימה ארוכה עם תוצרים"]]},
         **base},
        {"id": "s07", "title": "מ-brief למצגת, עם בקרה בקוד", "level": 0, "kind": "process",
         "steps": ["brief", "save_slides", "validate", "build_deck", "check"],
         "branch": {"options": ["סיום", "תיקון (עד 2)"], "labels": ["עבר", "נכשל"], "back_to": "validate"},
         "bullets": ["המחברת מנהלת את מספר הסבבים.", "כל סבב נשמר בתיקייה משלו.", "קובץ שלא נפתח מחדש הוא כישלון."], **base},
        {"id": "s08", "title": "מקורות", "level": 0, "kind": "sources", "notes": NOTES,
         "sources": ["lecture5", "lab1", "lab2", "lab3", "lab4", "slide-kit", "fleet-skill", "docs-messages", "docs-tools",
                     "docs-graph", "docs-agents", "docs-skills", "docs-backends", "python-pptx"]},
    ]})
