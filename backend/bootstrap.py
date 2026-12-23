"""啟動時自動檢查資料庫（不需要重新匯入 database_init.sql）。

做四件事，全部可重複執行：
1. 建立索引（課程查詢與衝突偵測用）。
2. 加上「結束時間必須晚於開始時間」的資料庫限制（= 課程不可跨日）。
   以 NOT VALID 加入：只檢查之後新增／修改的資料，不會因為舊的壞資料而失敗。
3. 灌入國定假日。以「年份」為單位，該年份已有國定假日就不再動，
   所以管理員在「休假日管理」刪掉的日期不會在重啟後又長回來。
4. 建立 active_courses 檢視表：排除落在國定假日、且沒有確認要上課的課。
"""
from collections import defaultdict
from datetime import datetime

from db import get_conn
from holidays_data import NATIONAL_HOLIDAYS


def ensure_schema_and_holidays():
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("CREATE INDEX IF NOT EXISTS idx_courses_date ON courses(course_date)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_courses_teacher ON courses(teacher_id)")
        cur.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_course_same_day') THEN
                    ALTER TABLE courses
                        ADD CONSTRAINT chk_course_same_day CHECK (end_time > start_time) NOT VALID;
                END IF;
            END $$;
            """
        )

        by_year = defaultdict(list)
        for d, name in NATIONAL_HOLIDAYS:
            by_year[int(d[:4])].append((datetime.strptime(d, "%Y-%m-%d").date(), name))
        seeded = 0
        for year, items in by_year.items():
            cur.execute(
                "SELECT 1 FROM holidays WHERE kind = 'national' AND EXTRACT(YEAR FROM hdate) = %s LIMIT 1",
                (year,),
            )
            if cur.fetchone():
                continue
            for d, name in items:
                cur.execute(
                    "INSERT INTO holidays (hdate, name, kind) VALUES (%s, %s, 'national') "
                    "ON CONFLICT (hdate, kind) DO NOTHING",
                    (d, name),
                )
                seeded += 1

        # 國定假日一律不上課（舊資料也適用）。不刪除任何課程，只是讓它不生效：
        # 查詢一律走 active_courses。holiday_ok = 使用者明確確認「這天仍要上課」。
        cur.execute("ALTER TABLE courses ADD COLUMN IF NOT EXISTS holiday_ok BOOLEAN NOT NULL DEFAULT FALSE")
        cur.execute(
            """
            CREATE OR REPLACE VIEW active_courses AS
            SELECT c.* FROM courses c
            WHERE c.holiday_ok OR NOT EXISTS (
                SELECT 1 FROM holidays h WHERE h.hdate = c.course_date AND h.kind = 'national'
            )
            """
        )

        cur.execute("SELECT COUNT(*) FROM courses WHERE end_time <= start_time")
        bad = cur.fetchone()[0]
        conn.commit()
        if seeded:
            print(f"[bootstrap] 已匯入 {seeded} 筆國定假日")
        if bad:
            print(
                f"[bootstrap] 警告：資料庫中有 {bad} 堂課的結束時間不晚於開始時間（疑似跨日），"
                "它們不會正常顯示在週日曆上。請在課程頁修正，或執行：\n"
                "    SELECT id, course_name, course_date, start_time, end_time FROM courses WHERE end_time <= start_time;"
            )
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
