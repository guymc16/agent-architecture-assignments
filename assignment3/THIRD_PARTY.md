# קוד ורעיונות ממקורות אחרים

## slide_kit.py ו-Lab 4 (Ed Donner)

- מקור: https://github.com/ed-donner/agents, commit `f940128bf4bd671159a85ff9cdecb18faebbe300`, תיקייה `4_langchain_langgraph`
- מה לקחנו: ב-`builder.py` את השימוש בשקופית ריקה (layout 6), את מידות השקופית ואת הרעיון של פונקציית עזר לתיבת טקסט; ב-`pipeline.py` את חיבור `create_deep_agent`, `FilesystemBackend` ו-`skills=["/skills/"]`.
- מה שינינו: `Presentation` אחד לכל המצגת, תבניות, RTL/LTR, בדיקות וגבולות. ה-Skill נכתב מחדש.

## הרצאה 5 (ד"ר פאול אברהמי)

- תרחיש "עוזר קורס", הקטלוג `COURSE_DATA` והכלי `course_lookup`, ודוגמאות הקוד לארבע הרמות (שקפים 4-20, 35, 60-61). הקטעים מופיעים ב-`workspace/source_notes.md`. במצגת, מתחת לכל כותרת של שקופית קוד, כתוב אם הקוד מהמקור, מותאם או חדש.

## הרישיון של ed-donner/agents

MIT License

Copyright (c) 2025 Ed Donner

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
