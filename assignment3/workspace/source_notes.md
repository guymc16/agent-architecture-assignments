# הערות מקור

קטעים שאספנו מראש מהמעבדות, מהרצאה 5 ומהתיעוד הרשמי, ונבדקו מולם ב-25.12.2026. הניסוח שלנו. מזהה המקור מופיע בסוגריים מרובעים ומתאים ל-sources.json. כל טענה טכנית במצגת צריכה להישען על שורה מכאן.

## התמונה הכוללת
- ארבע רמות, וכל אחת בנויה על הקודמות: אבני בניין (`langchain-core`, `langchain-openai`), תזמור (`langgraph`), סוכן (`create_agent` מ-`langchain`), מסגרת עבודה לסוכן (`create_deep_agent` מ-`deepagents`). בהרצאה 5 הרמה הרביעית נקראת "סביבת עבודה לסוכן", וב-Lab 1 היא נקראת Harness. [lab1, lecture5]
- מה המפתח מגדיר בכל רמה: הודעות וכלים והלולאה עצמה; מצב, צמתים וניתוב; מודל, כלים והנחיה; המשימה, הקבצים וה-Skills. [lab1, lecture5]
- רמה גבוהה חוסכת קוד תזמור. היא לא מבטיחה תשובה נכונה ולא מחליפה הרשאות, ראיות וגבולות. אפשר לשלב כמה רמות ביישום אחד. [lecture5]
- לשאלה קצרה עם כלי או שניים מספיק `create_agent`. Deep Agent מתאים למשימה רבת שלבים שיוצרת תוצרים. [lab4]

## התרחיש: עוזר קורס (הרצאה 5, שקפים 4 ו-9) [lecture5]
הנתונים בדויים. בקוד משתמשים בדיוק בשמות האלה:
```python
from langchain_core.tools import tool

COURSE_DATA = {
    "AI101": {"name": "AI Engineering", "prerequisite": "Python"},
    "DB201": {"name": "Databases", "prerequisite": "SQL"},
}

@tool
def course_lookup(code: str) -> dict:
    """Look up a course in the synthetic course catalog."""
    return COURSE_DATA.get(code.upper(), {"error": "Unknown course"})
```
`course_lookup.invoke({"code": "AI101"})` מחזיר `{'name': 'AI Engineering', 'prerequisite': 'Python'}`.

## רמה 1: אבני בניין
- `ChatOpenAI(model=...)` עוטף את הקריאה למודל. `invoke` מקבל מחרוזת או רשימת הודעות ומחזיר `AIMessage`, לא מחרוזת. הטקסט נמצא ב-`.text`. [lab1, docs-messages]
- סוגי הודעות: `SystemMessage`, `HumanMessage`, `AIMessage`, `ToolMessage`. אין זיכרון בין קריאות: שולחים שוב את כל ההיסטוריה. [lab1, docs-messages]
- `@tool` הופך פונקציה לכלי: שם הפונקציה, ה-docstring וה-type hints הם החוזה שהמודל רואה. [lab1, docs-tools]
- אחרי `@tool` השם `course_lookup` הוא אובייקט כלי (`StructuredTool`) ולא פונקציה רגילה, ולכן מפעילים אותו עם `invoke({"code": "AI101"})`. [lab1, docs-tools]
- `llm.bind_tools([course_lookup])` רק מפרסם את הכלי. התשובה עשויה לכלול `tool_calls` עם `name`, `args`, `id`. זו בקשה; הקוד שלנו הוא שמפעיל את הפונקציה. [lab1, lecture5]
- את התוצאה מחזירים כ-`ToolMessage(content=..., tool_call_id=call["id"])` וקוראים למודל שוב. שומרים בהיסטוריה גם את ה-`AIMessage` שביקש את הכלי. [lab1, lecture5]
- מגבלה: את הלולאה, הטיפול בשגיאות ותנאי העצירה כותבים לבד. [lab1]
- סבב ידני (הרצאה 5, שקפים 7, 10, 11, מקוצר):
```python
import json, os
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, ToolMessage

llm = ChatOpenAI(model=os.environ["OPENAI_MODEL"])
model_with_tools = llm.bind_tools([course_lookup])
messages = [HumanMessage("What is the prerequisite for AI101?")]
request = model_with_tools.invoke(messages)
messages.append(request)
for call in request.tool_calls:
    result = course_lookup.invoke(call["args"])
    messages.append(ToolMessage(json.dumps(result), tool_call_id=call["id"]))
print(model_with_tools.invoke(messages).text)
```

## רמה 2: תזמור עם StateGraph
- State הוא מבנה משותף (`TypedDict`). צומת הוא פונקציה שמקבלת את המצב ומחזירה עדכון חלקי. [lab2, docs-graph]
- בלי reducer עדכון מחליף את הערך הקודם. `Annotated[list, add_messages]` מצרף הודעות. [lab2, docs-graph]
- הסדר: מגדירים State, יוצרים `StateGraph(State)`, `add_node`, `add_edge`, ואז `compile()`. מפעילים עם `invoke`. [lab2]
- `add_conditional_edges(source, route, mapping)`: פונקציית הניתוב מקבלת את המצב ומחזירה את היעד הבא. היא שייכת לקשת ואינה צומת. בתרחיש שלנו: `add_conditional_edges("lookup", route, {"answer": "answer", "unknown": "unknown"})`. [docs-graph, lecture5]
- גרף לא חייב מודל. ב-Lab 2 הגרף הראשון רץ בלי LLM. [lab2]
- לולאת כלים מפורשת: צומת מודל, `ToolNode`, `tools_condition` וקשת חזרה. [lab2]
- זיכרון בין קריאות דורש checkpointer ו-`thread_id`. ה-reducer לבדו עובד רק בתוך ריצה אחת. [lab2, lecture5]
- `recursion_limit` מגביל צעדים (super-steps), לא טוקנים, זמן או כסף. חריגה זורקת `GraphRecursionError`. [docs-graph, lecture5]
- מגבלה: `TypedDict` לא מאמת ערכים בזמן ריצה, וכל מסלול שלא תכננו לא קיים. [lecture5]
- גרף מקומי (הרצאה 5, שקפים 14, 15, 17, 18):
```python
from typing_extensions import TypedDict
from langgraph.graph import StateGraph, START, END

class LookupState(TypedDict):
    course_code: str
    facts: dict
    answer: str

def lookup(state: LookupState) -> dict:
    return {"facts": COURSE_DATA.get(state["course_code"], {})}

def format_answer(state: LookupState) -> dict:
    facts = state["facts"]
    return {"answer": f'{facts["name"]}: {facts["prerequisite"]}'}
```
- ניתוב לקורס חסר (הרצאה 5, שקף 20): `route` מחזירה `"answer"` אם `state["facts"]` לא ריק, אחרת `"unknown"`; הצומת `unknown` מחזיר `{"answer": "Unknown course code"}`.

## רמה 3: create_agent
- `create_agent(model, tools, system_prompt, ...)` מחזיר גרף LangGraph מקומפל עם לולאת מודל-כלים. אין צורך ב-`compile()`. [lab3, docs-agents]
- זיכרון: `checkpointer=InMemorySaver()` ובכל קריאה `{"configurable": {"thread_id": "..."}}`. הזיכרון נעלם כשהתהליך נסגר. [lab3, lecture5]
- Middleware מריץ קוד שלנו בנקודות קבועות בלולאה, למשל `@wrap_tool_call` סביב כל כלי. יש גם מוכנים, כמו `ModelCallLimitMiddleware`. [lab3, lecture5]
- `response_format=Model` מחזיר אובייקט Pydantic ב-`structured_response`. סכימה בודקת מבנה, לא אמת. [lab3, lecture5]
- מגבלה: המודל מחליט אם לקרוא לכלי. צריך לבדוק את ה-`ToolMessage`, ולא רק את התשובה הסופית. [lecture5]
- דוגמה (הרצאה 5, שקף 35, מקוצר):
```python
from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

agent = create_agent(
    model=llm, tools=[course_lookup],
    system_prompt="Answer in one sentence. Use course_lookup.",
    checkpointer=InMemorySaver(),
)
config = {"configurable": {"thread_id": "student-1"}}
for text in ["What is the prerequisite for AI101?", "Which course did I ask about?"]:
    result = agent.invoke({"messages": [("user", text)]}, config)
    print(result["messages"][-1].text)
```
השאלה השנייה היא תוספת שלנו: התשובה עליה (AI101) אפשרית רק אם השיחה הקודמת נשמרה.

## רמה 4: create_deep_agent
- בנוי מעל `create_agent` ומוסיף כלי תכנון (`write_todos`), כלי קבצים (`read_file`, `write_file`, `edit_file`), סוכני משנה דרך הכלי `task`, ו-Skills. [lab4, lecture5]
- ה-backend קובע איפה הקבצים נשמרים. ברירת המחדל `StateBackend` שומרת במצב של השיחה; `FilesystemBackend(root_dir=..., virtual_mode=True)` כותב לדיסק, והסוכן רואה את `root_dir` בתור `/`. [docs-backends, lecture5]
- `virtual_mode=True` חוסם `..`, `~` ונתיבים מחוץ ל-`root_dir` בכלי הקבצים המובנים. הוא לא container, ולא מגביל כלי Python שכתבנו בעצמנו. [docs-backends, lecture5]
- Skill הוא תיקייה עם `SKILL.md`: ב-YAML יש `name` ו-`description`, ואחריהם הוראות. בתחילת הריצה נטענים רק השם והתיאור; את הקובץ המלא הסוכן קורא עם `read_file` כשהוא רלוונטי (progressive disclosure). הנתיב מועבר בפרמטר: `create_deep_agent(model=llm, backend=backend, skills=["/skills/"])`. [lab4, docs-skills]
- סוכן משנה מתאים כשיש חלק עצמאי בעבודה: הוא מקבל הקשר נקי ומחזיר תוצאה אחת. [lab4]
- מגבלות: יותר קריאות מודל, זמן ועלות; והודעה "שמרתי את הקובץ" אינה הוכחה. פותחים את הקובץ ובודקים. [lecture5]
- דוגמה (לפי הרצאה 5, שקפים 60-61, בתרחיש שלנו):
```python
from pathlib import Path
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend

workdir = Path("sandbox").resolve()
workdir.mkdir(exist_ok=True)
guide_agent = create_deep_agent(
    model=llm, tools=[course_lookup],
    system_prompt="Write short study guides. Use course_lookup.",
    backend=FilesystemBackend(root_dir=workdir, virtual_mode=True),
)
task = "Write a study guide for AI101 to /guide.md"
guide_agent.invoke({"messages": [("user", task)]})
print((workdir / "guide.md").is_file())
```

## איך המצגת הזאת נוצרת (עובדות על המערכת שלנו)
- הקלט הוא `brief.json`. Deep Agent אחד קורא את ה-Skill `four-levels-he-deck`, כותב `outline.json` בעזרת `save_slides`, בודק עם `validate_outline` ובונה עם `build_deck`. [docs-skills, python-pptx]
- חתימות הכלים: `save_slides(slides, skill_version)`, `validate_outline(spec_path)`, `build_deck(spec_path, output_name)`. את הדוח של סבב קודם הסוכן מקבל בהודעה, לא מקובץ. [slide-kit, python-pptx]
- במקור `build_slide` יוצר `Presentation` חדש ושומר בכל קריאה, ולכן קריאה שנייה דורסת את הראשונה. אצלנו `build_deck` יוצר `Presentation` אחד, מוסיף את כל השקופיות ושומר פעם אחת. [slide-kit, lab4]
- ה-Skill המקורי `fleet-slide` מגדיר תוצר של שקופית אחת בלבד, ולכן כתבנו Skill חדש. [fleet-skill]
- בדיקת outline נעשית בכלי `validate_outline`, לפני הבנייה: כיסוי הרמות, שדות, הערות מרצה, מקורות וקוד. בשלב הזה רצות דוגמאות הקוד המקומיות, והפלט שלהן מושווה לפלט שכתוב בשקופית. הכלי `build_deck` חוזר על הבדיקה הזאת, ומסרב לבנות אם נמצא ליקוי. [lecture5]
- בדיקת הקובץ היא שלב אחר, אחרי הבנייה: הקובץ השמור נפתח מחדש ונבדקים מספר שקופיות, כותרות והערות, כל טקסט מול outline, RTL ו-LTR, גבולות, גופן וגודל, וגלישת טקסט. בבדיקת הקובץ לא מריצים קוד. [python-pptx]
- הבנייה הראשונה, ואחריה לכל היותר שני סבבי תיקון. הבנייה הראשונה לא נספרת כתיקון. כל סבב נשמר בתיקייה נפרדת עם ה-spec והדוח שלו. קוד Python מנהל את הגבול, לא המודל. [lecture5]
- משוב של מודל נרשם בנפרד ולא קובע אם הקובץ תקין. סטטוס הריצה: `passed` אם הבדיקות עברו ואין הערה פתוחה, `needs_review` אם הקובץ תקין אבל נשארה הערה פתוחה או שהמשוב לא הושלם, `failed` אם הסבב האחרון לא עבר את הבדיקות. [lecture5]
- הדוגמאות המקומיות רצות בפועל, והפלט שלהן מסומן "נמדד בהרצה". דוגמאות שצריכות מודל מסומנות "להמחשה". [lecture5]
