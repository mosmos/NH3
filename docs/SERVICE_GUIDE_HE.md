# מדריך קצר לשירות עיבוד DWG

כתובת הבסיס של השירות:

`https://dgtagsteumppr.tlv.gov.il/process-dwg`

בכל בקשה יש לציין `env=prod` לייצור או `env=ppr` לסביבת הבדיקות. יש להשתמש באותה סביבה גם בשליחת הבקשה וגם בבדיקת המצב.

## בדיקת תקינות

**GET** [בדיקת שירות הייצור](https://dgtagsteumppr.tlv.gov.il/process-dwg/health?env=prod)

תגובה תקינה לדוגמה:

```json
{
  "environment": "prod",
  "status": "ok",
  "checks": {
    "sql_server": {"ok": true},
    "chelkot_sql_server": {"ok": true},
    "dwg_folder": {"ok": true}
  }
}
```

אם `status` הוא `degraded`, יש לבדוק איזו בדיקה נכשלה. גם במקרה זה השירות מחזיר HTTP 200. בדיקת התקינות אינה מאשרת הרשאות כתיבה למסד הנתונים.

## שליחת קובץ לעיבוד

**POST** `https://dgtagsteumppr.tlv.gov.il/process-dwg/api/process-dwg?env=prod`

כותרת: `Content-Type: application/json`

```json
{
  "id_hesder": "80115",
  "k_sug_mapa": 1,
  "dwg_file_name": "80115.dwg",
  "mishtamesh": "client"
}
```

`id_hesder` הוא מחרוזת מספרית; הערכים האפשריים של `k_sug_mapa` הם 0, 1 או 2. השדה `mishtamesh` אינו חובה. יש לציין שם קובץ בלבד: הקובץ חייב להיות קיים בתיקייה המוגדרת בשרת, ואינו מועלה בבקשה.

הבקשה ממתינה לסיום העיבוד, שעשוי להימשך מספר דקות. בתגובה יש לבדוק את `success` ולשמור את `id_teina`; גם תגובת HTTP 200 עשויה לציין `"success": false`. אין לשלוח שוב אוטומטית לאחר פסק זמן, שכן העיבוד הקודם עדיין עשוי לפעול. שליחה לייצור משנה נתונים.

## בדיקת מצב טעינה

**GET** `https://dgtagsteumppr.tlv.gov.il/process-dwg/api/status/12345?env=prod`

יש להחליף את `12345` בערך `id_teina` הידוע. הבקשה המקורית מחזירה מזהה זה בדרך כלל רק לאחר סיום העיבוד.

```json
{
  "environment": "prod",
  "id_teina": 12345,
  "k_status_teina": 4,
  "status_text": "Completed Successfully",
  "id_hesder": "80115",
  "k_sug_mapa": 1,
  "version": 0,
  "dwg_path": "\\\\server\\share\\80115.dwg"
}
```

ערכי מצב: `1` — התחיל, `4` — הסתיים בהצלחה, `5` — שגיאה.
