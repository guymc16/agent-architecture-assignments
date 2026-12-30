# סוגי שקופיות

בכל שקופית חובה: `id`, `title`, `level`, `kind`, `notes`, `sources`. השדה `level` הוא 1 עד 4 בשקופיות של רמה, ו-0 בשאר. כותרת: עד 48 תווים, שורה אחת.

| kind | שדות נוספים | מגבלות |
|---|---|---|
| `title` | `bullets` | נקודה אחת: כותרת המשנה מה-brief |
| `objectives` | `bullets` | 3-4 נקודות, כל אחת מתחילה בפועל |
| `architecture` | `layers`, `bullets` | ארבע שכבות מרמה 1 עד 4, בסדר הזה; `name`, `api`, `role` (עד 60 תווים). נקודה אחת לסיכום |
| `concept` | `bullets`, `steps`, `branch`, `api` | 3-4 נקודות עד 110 תווים; `steps` הם 3-5 תחנות של עד 16 תווים בזרימה (לפני `branch` מספיקות 2); `api` הוא 1-3 שורות קוד עד 80 תווים, הקריאות העיקריות בלבד |
| `code` | `code`, `code_origin`, `depends_on`, `runs_locally`, `code_input`, `expected_output`, `output_kind`, `bullets` | `code_input` ו-`expected_output` עד 4 שורות של 34 תווים בערך; 1-2 נקודות עד 80 תווים |
| `limits` | `expected`, `limitation`, `use_case`, `developer_duty` | כל שדה 1-2 משפטים, עד 170 תווים |
| `comparison` | `table`, `bullets` | עד 5 עמודות ועד 6 שורות; תא עד 45 תווים; נקודה אחת עם המסקנה |
| `process` | `steps`, `branch`, `bullets` | עד 5 תחנות של עד 12 תווים, ו-`branch` עם `back_to`; 3 נקודות |
| `summary` | `bullets` | 3-5 נקודות |
| `sources` | | הרשימה נבנית אוטומטית מ-`sources.json` |

`bullets` הוא רשימת מחרוזות בלי סימן תבליט. ב-`table` יש `headers` ו-`rows`; העמודה הראשונה היא שם השורה.

`branch` מצייר הסתעפות אחרי התחנה האחרונה ב-`steps` (2 עד 5 תחנות). האפשרות הראשונה למעלה והשנייה למטה. ממלאים בדיוק אחד מהשניים: `then` אם שתי האפשרויות נפגשות, או `back_to` אם השנייה חוזרת לתחנה קודמת. `labels` הם התנאים, עד 8 תווים.

```json
"steps": ["קלט", "בדיקה"],
"branch": {"options": ["סיום", "תיקון"], "labels": ["עבר", "נכשל"], "back_to": "בדיקה"}
```

בטבלת ההשוואה הראשונה השורות הן ארבע הרמות, והעמודות: רמה, API מרכזי, מה המפתח מגדיר, מי מפעיל כלי, מתי מתאים.
