# deck-agent: מחולל מצגת עם Deep Agent ו-Skill (מטלה 3)

**קורס:** מערכות בינה מלאכותית · **מרצה:** ד"ר פאול אברהמי

**מגישים:** Or Levy, Guy Michaeli, Itay Eisner, Omer Benjo

המערכת שלנו מקבלת brief קצר ומפיקה מצגת PowerPoint בעברית, בת 24 שקופיות, על ארבע רמות ההפשטה של LangChain. Deep Agent קורא Skill, כותב outline, בודק אותו ובונה את הקובץ. קוד Python בודק את התוצר אחרי כל סבב. אחרי הבנייה הראשונה מותרים לכל היותר שני סבבי תיקון.

## איפה מתחילים

| רוצים | פותחים |
|---|---|
| לראות את התוצר | `submission/deck.pptx` או `submission/deck.pdf` |
| לעבור על התהליך | `assignment_03.ipynb` (עם פלטים שמורים) |
| לבדוק בלי מפתח ובלי עלות | `uv run python build_local.py` |

## התקנה

נדרשים Python 3.12 ו-[uv](https://docs.astral.sh/uv/). הגרסאות המדויקות נמצאות ב-`uv.lock`.

```bash
cd assignment3
uv sync --locked
```

## הרצה

### בנייה ובדיקה מקומית, בלי מודל

```bash
uv run python build_local.py                # בונה מחדש מ-submission/outline.json ומשווה למצגת שהוגשה
uv run python build_local.py --check-only   # רק בודק את הקובץ שהוגש
uv run python failure_demos.py              # שלושת מקרי הכשל היזומים
uv run pytest -q                            # בדיקות הקוד
```

### התהליך המלא עם הסוכן

דורש מפתח OpenAI ועולה כסף.

```bash
copy .env.example .env                      # macOS/Linux: cp .env.example .env. ממלאים OPENAI_API_KEY
uv run python run_agent.py                  # ריצה חדשה, נשמרת ב-workspace/runs/run_<תאריך>
uv run python run_agent.py --base run_<תאריך> --comments workspace/comments/final_3.md   # תיקון ריצה קיימת לפי קובץ הערות
uv run python live_examples.py              # מריץ את דוגמאות הקוד שדורשות מודל
```

במחברת: `RUN_AGENT=1` ב-`.env` מפעיל את הסוכן. עם `RUN_AGENT=0` (ברירת המחדל) היא טוענת את התוצרים שהוגשו.

## משתני סביבה

| משתנה | ברירת מחדל | תפקיד |
|---|---|---|
| `OPENAI_API_KEY` | | נדרש רק לתהליך המלא |
| `OPENAI_MODEL` | `gpt-5.4` | מודל הסוכן |
| `REVIEW_MODEL` | `gpt-5.4` | מודל שנותן משוב על הטקסט |
| `MODEL_CALLS_PER_ROUND`, `MODEL_CALLS_TOTAL` | 30, 60 | גבול קריאות המודל של הסוכן |
| `MAX_MINUTES` | 25 | גבול זמן בדקות. נבדק לפני כל סבב ולפני כל קריאת מודל |
| `RUN_AGENT` | 0 | האם המחברת מפעילה את הסוכן |

## מבנה התיקייה

| קובץ | תפקיד |
|---|---|
| `workspace/brief.json`, `sources.json`, `source_notes.md` | הקלט: מה לבנות, המקורות, וקטעים מתוכם |
| `workspace/skills/four-levels-he-deck/` | קובץ Skill ושני קובצי עזר |
| `schema.py` | מבנה של outline, עם Pydantic |
| `builder.py` | `add_slide` ו-`build_presentation`: מצגת אחת, שמירה אחת |
| `checks.py`, `textfit.py` | בדיקות הקבלה, ומדידת גובה טקסט |
| `examples.py` | הרצת דוגמאות הקוד המקומיות בתהליך נפרד |
| `paths.py` | הגבלת קלט ופלט לתיקיית העבודה |
| `agent_tools.py` | שלושת הכלים: `save_slides`, `validate_outline`, `build_deck` |
| `pipeline.py` | הסוכן, היומן, לולאת התיקון והמשוב |
| `render.py` | ייצוא PDF ותמונות ומדידת גלישה ב-PowerPoint |
| `run_agent.py`, `build_local.py` | הפעלת הסוכן, ובנייה מקומית בלי מודל |
| `failure_demos.py`, `live_examples.py`, `tests/` | מקרי הכשל, הדוגמאות החיות והבדיקות |
| `submission/` | התוצרים הסופיים והראיות (פירוט למטה) |
| `workspace/comments/` | קובצי ההערות שהסוכן קיבל בשלוש הפעלות התיקון |
| `changes.md` | יומן הניסויים והשינויים |
| `THIRD_PARTY.md` | קוד ורעיונות ממקורות אחרים, ורישיון |

### מה יש ב-submission

| קובץ | תוכן |
|---|---|
| `deck.pptx`, `deck.pdf`, `outline.json` | המצגת, קובץ PDF תואם, והמפרט שממנו נבנו |
| `runs/1_create/` | יצירת המצגת מתוך `brief.json`, עם Skill 1.8 |
| `runs/2_comments/` | תיקון לפי `workspace/comments/final_1.md`, עם Skill 1.9 |
| `runs/3_comments/` | תיקון של s20 עד s22 לפי `workspace/comments/final_2.md`, עם Skill 1.10 |
| `runs/4_comments/` | תיקון של s20 לפי `workspace/comments/final_3.md`, עם Skill 1.11. המצגת הסופית היא מההפעלה הזאת. שורה אחת ביומן פגומה (הסבר ב-`changes.md`) |
| `earlier_runs/` | יומנים של ארבע הפעלות קודמות, מגרסאות קודמות של הקוד. לא מהן נוצרה המצגת |
| `trace.jsonl` בכל הפעלה | יומן: קריאת `SKILL.md`, כתיבת outline, הבדיקות, `build_deck` והתיקונים |
| `round_N.json`, `round_N_outline.json` | הדוח והמפרט של כל סבב |
| `summary.json`, `skill_evidence.json` | סיכום ההפעלה, וכללים של Skill שמופיעים בתוצר |
| `failure_demos.json` | מקרי הכשל היזומים |
| `live_examples.json` | הרצה חיה של דוגמאות הקוד שדורשות מודל |

## איך זה עובד

1. הסוכן קורא את `SKILL.md` ואת קובצי העזר, ואז את `brief.json` והמקורות.
2. הוא כותב outline בכמה קריאות של `save_slides`. הסכימה נבדקת בכל קריאה.
3. `validate_outline` בודק כיסוי, הערות, מקורות וקוד, ומריץ את הדוגמאות המקומיות.
4. `build_deck` חוזר על הבדיקה הזאת ומסרב לבנות אם נמצא ליקוי. אחרת הוא בונה ושומר פעם אחת. אחר כך הוא פותח מחדש את הקובץ השמור ובודק אותו, בלי להריץ קוד.
5. Python בודק שוב את הקובץ מהדיסק, מודד גלישה ב-PowerPoint אם הוא זמין, ומבקש משוב ממודל נפרד. כל הערה חייבת לצטט את השקופית, ואם היא סותרת מקור גם את הערות המקור. הקוד מחפש את הציטוט, ורושם ביומן את השורות ואת מזהי המקורות שנמצאו (`evidence`). הערה שהציטוט שלה לא נמצא לא מפעילה תיקון, ומופיעה בסיכום תחת `unverified_comments`.
6. אם יש ליקויים, הם חוזרים לסוכן כדוח. אחרי שני תיקונים עוצרים. מודל המשוב עובר על כל סבב שעבר את הבדיקות, גם על האחרון.

הסטטוס נקבע לפי הסבב האחרון:

| סטטוס | משמעות |
|---|---|
| `passed` | הבדיקות הדטרמיניסטיות עברו, המשוב הושלם ואין הערת `must_fix` פתוחה |
| `needs_review` | הקובץ תקין, אבל נשארה הערת `must_fix`, מודל המשוב לא סיים לבדוק, או שהסוכן נעצר בשגיאה אחרי הבנייה |
| `failed` | הסבב האחרון לא עבר. אם סבב קודם עבר, הוא רשום ב-`last_passing_round` ולא נחשב להצלחה |

בכל מקרה הליקויים שנשארו מופיעים ב-`open_issues`.

## ייצוא ה-PDF

קובץ PDF נוצר אוטומטית מהמצגת בעזרת PowerPoint, דרך `render.py`, בלי עריכה. ידנית: בתפריט File בוחרים Export ואז PDF.

## מגבלות ידועות

- הרינדור והמדידה ב-PowerPoint עובדים רק ב-Windows. במחשב אחר נרשם `powerpoint_check: skipped`, ונשארת הבדיקה לפי מדידת הגופן.
- העיצוב מניח שהגופנים Arial ו-Consolas מותקנים. גופן חלופי ישנה את רוחב הקוד.
- ריצה חדשה של הסוכן תיתן ניסוח אחר. מה שניתן לשחזור מדויק הוא הבנייה מ-`outline.json`.
- הבדיקות לא מוכיחות שההסברים נכונים. לכן עברנו על כל 24 השקופיות ועל הערות המרצה לפני ההגשה.
- דוגמאות הקוד רצות בתהליך נפרד, בלי מפתחות ועם הגבלת זמן. נחסמות גישה לקבצים מחוץ לתיקייה הזמנית (חוץ מקריאה של התקנת Python), הפעלת תהליכים ורשת. החסימה היא audit hook של Python ולא sandbox של מערכת ההפעלה, ולכן היא לא מגינה מפני קוד עוין במכוון.
- מגבלת הזמן לא קוטעת קריאת מודל שכבר התחילה. קריאה בודדת מוגבלת ל-240 שניות, עם עד שני ניסיונות חוזרים.
