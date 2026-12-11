import uuid
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, request
from db import get_conn

courses_bp = Blueprint("courses", __name__)

# 國定假日（資料來源：行政院人事行政總處辦公日曆表，含補假）。
# 只在 holidays 資料表是空的時候寫入一次；之後由管理員在畫面上增刪，不會被覆蓋。
# 各級學校適用的行事曆可能和政府機關不同，所以管理員也可以刪除或新增。
def _range(start, days, name):
    d0 = datetime.strptime(start, "%Y-%m-%d")
    return [((d0 + timedelta(days=i)).strftime("%Y-%m-%d"), name) for i in range(days)]


NATIONAL_HOLIDAYS = (
    [("2026-01-01", "開國紀念日")]
    + _range("2026-02-16", 5, "農曆春節")
    + [("2026-02-27", "和平紀念日（補假）"), ("2026-02-28", "和平紀念日"),
       ("2026-04-03", "兒童節（補假）"), ("2026-04-04", "兒童節"), ("2026-04-05", "清明節"), ("2026-04-06", "清明節（補假）"),
       ("2026-05-01", "勞動節"), ("2026-06-19", "端午節"), ("2026-09-25", "中秋節"), ("2026-09-28", "教師節"),
       ("2026-10-09", "國慶日（補假）"), ("2026-10-10", "國慶日"), ("2026-10-25", "光復節"), ("2026-10-26", "光復節（補假）"),
       ("2026-12-25", "行憲紀念日"),
       ("2027-01-01", "開國紀念日")]
    + _range("2027-02-04", 7, "農曆春節")
    + [("2027-02-28", "和平紀念日"), ("2027-03-01", "和平紀念日（補假）"),
       ("2027-04-04", "兒童節"), ("2027-04-05", "清明節"), ("2027-04-06", "兒童節（補假）"),
       ("2027-04-30", "勞動節（補假）"), ("2027-05-01", "勞動節"), ("2027-06-09", "端午節"),
       ("2027-09-15", "中秋節"), ("2027-09-28", "教師節"),
       ("2027-10-10", "國慶日"), ("2027-10-11", "國慶日（補假）"), ("2027-10-25", "光復節"),
       ("2027-12-24", "行憲紀念日（補假）"), ("2027-12-25", "行憲紀念日"), ("2027-12-31", "開國紀念日（補假）")]
)

COURSE_SELECT = """
    SELECT c.id, c.course_name, c.teacher_id, u.username,
           c.room_id, r.room_code, c.course_date, c.start_time, c.end_time, c.status, c.series_id
    FROM courses c
    LEFT JOIN users u ON c.teacher_id = u.id
    LEFT JOIN rooms r ON c.room_id = r.id
"""


# ---------- 共用小工具 ----------
def row_to_course(row):
    return {
        "id": row[0],
        "course_name": row[1],
        "teacher_id": row[2],
        "teacher_name": row[3],
        "room_id": row[4],
        "room_code": row[5],
        "course_date": str(row[6]),
        "start_time": str(row[7])[:5],
        "end_time": str(row[8])[:5],
        "status": row[9],
        "series_id": row[10],
    }


def current_user(cursor):
    """由 X-User-Id 標頭向資料庫查出登入者與角色（找不到回傳 None）"""
    uid = request.headers.get("X-User-Id", "")
    if not uid.isdigit():
        return None
    cursor.execute(
        """
        SELECT u.id, u.username, r.name
        FROM users u LEFT JOIN roles r ON u.role_id = r.id
        WHERE u.id = %s AND u.status = 'approved'
        """,
        (int(uid),),
    )
    row = cursor.fetchone()
    if not row:
        return None
    return {"id": row[0], "username": row[1], "role": row[2]}


def valid_time(value):
    try:
        return datetime.strptime(value[:5], "%H:%M").strftime("%H:%M")
    except Exception:
        return None


def valid_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d")
    except Exception:
        return None


def find_conflicts(cursor, course_id, teacher_id, room_id, date, start, end):
    """回傳與這筆課程時間衝突的項目（其他課程、已核准的空間借用）"""
    result = []
    cursor.execute(
        """
        SELECT c.id, c.course_name, c.room_id, c.teacher_id
        FROM courses c
        WHERE c.course_date = %s AND c.id <> %s
          AND c.start_time < %s AND %s < c.end_time
        """,
        (date, course_id or 0, end, start),
    )
    for cid, name, c_room, c_teacher in cursor.fetchall():
        if room_id and c_room == room_id:
            result.append({"type": "room", "message": f"教室與「{name}」撞期"})
        if teacher_id and c_teacher == teacher_id:
            result.append({"type": "teacher", "message": f"老師時段與「{name}」撞期"})
    if room_id:
        cursor.execute(
            """
            SELECT id FROM bookings
            WHERE room_id = %s AND booking_date = %s AND status = 'approved'
              AND start_time < %s AND %s < end_time
            """,
            (room_id, date, end, start),
        )
        if cursor.fetchone():
            result.append({"type": "booking", "message": "該教室該時段已有核准的借用"})
    return result


def schedule_blockers(cursor, exclude, teacher_id, room_id, date, start, end):
    """要把課程「排定」時的阻擋條件：只和『已排定』的課、已核准的借用比對（待排定的課彼此不算）"""
    result = []
    ids = list(exclude) if isinstance(exclude, (list, tuple, set)) else [exclude]
    cursor.execute(
        """
        SELECT c.course_name, c.room_id, c.teacher_id
        FROM courses c
        WHERE c.course_date = %s AND c.id <> ALL(%s) AND c.status = 'scheduled'
          AND c.start_time < %s AND %s < c.end_time
        """,
        (date, ids, end, start),
    )
    for name, c_room, c_teacher in cursor.fetchall():
        if room_id and c_room == room_id:
            result.append(f"教室與已排定的「{name}」撞期")
        if teacher_id and c_teacher == teacher_id:
            result.append(f"老師時段與已排定的「{name}」撞期")
    if room_id:
        cursor.execute(
            """
            SELECT id FROM bookings
            WHERE room_id = %s AND booking_date = %s AND status = 'approved'
              AND start_time < %s AND %s < end_time
            """,
            (room_id, date, end, start),
        )
        if cursor.fetchone():
            result.append("該教室該時段已有核准的借用")
    return result


def holiday_hits(cursor, dates):
    """回傳這些日期中屬於放假日的，格式「2026-12-25 行憲紀念日」"""
    dates = sorted(set(dates))
    if not dates:
        return []
    cursor.execute(
        "SELECT hdate, string_agg(name, '、') FROM holidays WHERE hdate = ANY(%s::date[]) GROUP BY hdate ORDER BY hdate",
        (dates,),
    )
    return [f"{d} {n}" for d, n in cursor.fetchall()]


_tables_ready = False


def ensure_tables(conn, cursor):
    """學生選課 / 追蹤用的資料表：第一次呼叫時自動建立，不需要改 database_init.sql"""
    global _tables_ready
    if _tables_ready:
        return
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS course_selections (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, course_id)
        );
        CREATE TABLE IF NOT EXISTS course_follows (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            course_name VARCHAR(100) NOT NULL,
            teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, course_name, teacher_id)
        );
        """
    )
    # 每週固定課程：同一批新增的課共用 series_id；放假日資料表
    cursor.execute(
        """
        ALTER TABLE courses ADD COLUMN IF NOT EXISTS series_id VARCHAR(36);
        CREATE INDEX IF NOT EXISTS idx_courses_series ON courses(series_id);
        CREATE TABLE IF NOT EXISTS holidays (
            id SERIAL PRIMARY KEY,
            hdate DATE NOT NULL,
            name VARCHAR(100) NOT NULL,
            kind VARCHAR(10) NOT NULL DEFAULT 'school',
            UNIQUE (hdate, kind)
        );
        """
    )
    cursor.execute("SELECT COUNT(*) FROM holidays")
    if cursor.fetchone()[0] == 0:
        cursor.executemany(
            "INSERT INTO holidays (hdate, name, kind) VALUES (%s, %s, 'national') ON CONFLICT DO NOTHING",
            NATIONAL_HOLIDAYS,
        )
    conn.commit()
    _tables_ready = True


def db_call(handler):
    """統一處理連線、錯誤與關閉"""
    conn = cursor = None
    try:
        conn = get_conn()
        cursor = conn.cursor()
        ensure_tables(conn, cursor)
        return handler(conn, cursor)
    except Exception as e:
        if conn:
            conn.rollback()
        return jsonify({"message": f"伺服器錯誤：{e}"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# ---------- API ----------
@courses_bp.route("/api/courses", methods=["GET"])
def get_courses():
    """所有課程（週日曆用）。需登入。"""
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        # 學生只看得到老師已排定的課；待排定的課只有老師與管理員看得到
        where = " WHERE c.status = 'scheduled'" if user["role"] == "User" else ""
        cur.execute(COURSE_SELECT + where + " ORDER BY c.course_date, c.start_time")
        return jsonify({"courses": [row_to_course(r) for r in cur.fetchall()]}), 200
    return db_call(run)


@courses_bp.route("/api/courses/mine", methods=["GET"])
def get_my_courses():
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        cur.execute(
            COURSE_SELECT + " WHERE c.teacher_id = %s ORDER BY c.course_date, c.start_time",
            (user["id"],),
        )
        return jsonify({"courses": [row_to_course(r) for r in cur.fetchall()]}), 200
    return db_call(run)


@courses_bp.route("/api/teachers", methods=["GET"])
def get_teachers():
    """管理員指派課程時使用的老師清單"""
    def run(conn, cur):
        user = current_user(cur)
        if not user or user["role"] != "Admin":
            return jsonify({"message": "僅管理員可使用"}), 403
        cur.execute(
            """
            SELECT u.id, u.username FROM users u
            JOIN roles r ON u.role_id = r.id
            WHERE r.name = 'Teacher' AND u.status = 'approved'
            ORDER BY u.username
            """
        )
        return jsonify({"teachers": [{"id": r[0], "username": r[1]} for r in cur.fetchall()]}), 200
    return db_call(run)


@courses_bp.route("/api/courses", methods=["POST"])
def create_course():
    """老師登記志願（status=wish）；管理員可指定老師與狀態"""
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        if user["role"] not in ("Admin", "Teacher"):
            return jsonify({"message": "僅老師或管理員可新增課程"}), 403

        data = request.get_json(silent=True) or {}
        name = (data.get("course_name") or "").strip()
        date = valid_date(data.get("course_date") or "")
        start = valid_time(data.get("start_time") or "")
        end = valid_time(data.get("end_time") or "")
        room_id = data.get("room_id") or None
        if not name or not date or not start or not end:
            return jsonify({"message": "請填寫課程名稱、日期與起訖時間"}), 400
        if start >= end:
            return jsonify({"message": "結束時間必須晚於開始時間"}), 400

        if user["role"] == "Admin":
            teacher_id = data.get("teacher_id") or user["id"]
            status = data.get("status") if data.get("status") in ("wish", "scheduled") else "scheduled"
        else:
            teacher_id = user["id"]
            status = "wish"

        cur.execute(
            """
            INSERT INTO courses (course_name, teacher_id, room_id, course_date, start_time, end_time, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id
            """,
            (name, teacher_id, room_id, date, start, end, status),
        )
        new_id = cur.fetchone()[0]
        conflicts = find_conflicts(cur, new_id, teacher_id, room_id, date, start, end)
        holidays = holiday_hits(cur, [date])
        conn.commit()
        return jsonify({"message": "課程已新增", "id": new_id, "conflicts": conflicts, "holidays": holidays}), 201
    return db_call(run)


@courses_bp.route("/api/courses/<int:course_id>", methods=["PUT"])
def update_course(course_id):
    """修改課程（也供拖拉使用）。老師只能改自己的。
    apply="following"：同一個每週系列中、這堂之後的課一起套用（日期位移同樣天數，時間／教室／課名一起改）。
    老師改動「已排定」的課時，不能和其他已排定的課或核准借用衝突，否則整批不修改。"""
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401

        cur.execute(
            "SELECT course_name, teacher_id, room_id, course_date, start_time, end_time, status, series_id "
            "FROM courses WHERE id = %s",
            (course_id,),
        )
        old = cur.fetchone()
        if not old:
            return jsonify({"message": "找不到課程"}), 404
        is_admin = user["role"] == "Admin"
        if not is_admin and old[1] != user["id"]:
            return jsonify({"message": "只能調整自己的課程"}), 403

        data = request.get_json(silent=True) or {}
        old_date, old_start, old_end = str(old[3]), str(old[4])[:5], str(old[5])[:5]
        name = (data.get("course_name") or old[0]).strip()
        date = valid_date(data["course_date"]) if "course_date" in data else old_date
        start = valid_time(data["start_time"]) if "start_time" in data else old_start
        end = valid_time(data["end_time"]) if "end_time" in data else old_end
        room_id = (data.get("room_id") or None) if "room_id" in data else old[2]
        if not name or not date or not start or not end:
            return jsonify({"message": "資料格式錯誤"}), 400
        if start >= end:
            return jsonify({"message": "結束時間必須晚於開始時間"}), 400

        teacher_id, status = old[1], old[6]
        if is_admin:
            teacher_id = data.get("teacher_id") or old[1]
            if data.get("status") in ("wish", "scheduled"):
                status = data["status"]

        cur.execute(
            """
            UPDATE courses SET course_name=%s, teacher_id=%s, room_id=%s,
                   course_date=%s, start_time=%s, end_time=%s, status=%s
            WHERE id=%s
            """,
            (name, teacher_id, room_id, date, start, end, status, course_id),
        )
        # moved: (id, teacher, room, date, start, end, status, 是否有實際變動)
        moved = [(course_id, teacher_id, room_id, date, start, end, status,
                  (date, start, end, room_id) != (old_date, old_start, old_end, old[2]))]

        if data.get("apply") == "following" and old[7]:
            delta = (datetime.strptime(date, "%Y-%m-%d") - datetime.strptime(old_date, "%Y-%m-%d")).days
            cur.execute(
                """
                SELECT id, course_date, start_time, end_time, room_id, status FROM courses
                WHERE series_id = %s AND id <> %s AND teacher_id = %s
                  AND (course_date > %s OR (course_date = %s AND start_time > %s))
                ORDER BY course_date, start_time
                """,
                (old[7], course_id, old[1], old[3], old[3], old[4]),
            )
            for cid, cdate, cs, ce, croom, cstatus in cur.fetchall():
                nd = (cdate + timedelta(days=delta)).strftime("%Y-%m-%d")
                nroom = room_id if "room_id" in data else croom
                cur.execute(
                    "UPDATE courses SET course_name=%s, teacher_id=%s, room_id=%s, course_date=%s, "
                    "start_time=%s, end_time=%s WHERE id=%s",
                    (name, teacher_id, nroom, nd, start, end, cid),
                )
                moved.append((cid, teacher_id, nroom, nd, start, end, cstatus,
                              (nd, start, end, nroom) != (str(cdate), str(cs)[:5], str(ce)[:5], croom)))

        if not is_admin:
            group = [m[0] for m in moved]
            problems = []
            for cid, tid, rid, d, s_, e_, st, changed in moved:
                if st == "scheduled" and changed:
                    bl = schedule_blockers(cur, group, tid, rid, d, s_, e_)
                    if bl:
                        problems.append(f"{d}：{bl[0]}")
            if problems:
                conn.rollback()
                more = "…" if len(problems) > 3 else ""
                return jsonify({"message": "無法調整，已排定的課會衝突 → " + "；".join(problems[:3]) + more}), 409

        # 課名或老師改了，而舊名稱已經沒有任何場次：把「選整門課」的學生一起帶過去
        if (old[0], old[1]) != (name, teacher_id):
            cur.execute("SELECT 1 FROM courses WHERE course_name = %s AND teacher_id = %s LIMIT 1", (old[0], old[1]))
            if not cur.fetchone():
                cur.execute(
                    """
                    UPDATE course_follows f SET course_name = %s, teacher_id = %s
                    WHERE f.course_name = %s AND f.teacher_id = %s
                      AND NOT EXISTS (SELECT 1 FROM course_follows g
                                      WHERE g.user_id = f.user_id AND g.course_name = %s AND g.teacher_id = %s)
                    """,
                    (name, teacher_id, old[0], old[1], name, teacher_id),
                )

        conflicts = find_conflicts(cur, course_id, teacher_id, room_id, date, start, end)
        holidays = holiday_hits(cur, [m[3] for m in moved if m[7]])
        conn.commit()
        return jsonify({"message": "課程已更新", "conflicts": conflicts, "holidays": holidays, "updated": len(moved)}), 200
    return db_call(run)


@courses_bp.route("/api/courses/recurring", methods=["POST"])
def create_recurring():
    """一鍵新增每週固定的課：指定星期幾、時間、起訖日期，自動略過放假日。"""
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        if user["role"] not in ("Admin", "Teacher"):
            return jsonify({"message": "僅老師或管理員可新增課程"}), 403

        data = request.get_json(silent=True) or {}
        name = (data.get("course_name") or "").strip()
        start = valid_time(data.get("start_time") or "")
        end = valid_time(data.get("end_time") or "")
        d_from = valid_date(data.get("from_date") or "")
        d_to = valid_date(data.get("to_date") or "")
        room_id = data.get("room_id") or None
        days = {int(x) for x in (data.get("weekdays") or []) if str(x).isdigit() and 1 <= int(x) <= 7}
        if not name or not start or not end or not d_from or not d_to or not days:
            return jsonify({"message": "請填寫課程名稱、星期、時間與起訖日期"}), 400
        if start >= end:
            return jsonify({"message": "結束時間必須晚於開始時間"}), 400
        t0, t1 = datetime.strptime(d_from, "%Y-%m-%d"), datetime.strptime(d_to, "%Y-%m-%d")
        if t1 < t0:
            return jsonify({"message": "結束日期不能早於開始日期"}), 400
        if (t1 - t0).days > 250:
            return jsonify({"message": "範圍太長，一次最多約 35 週"}), 400

        if user["role"] == "Admin":
            teacher_id = data.get("teacher_id") or user["id"]
            status = data.get("status") if data.get("status") in ("wish", "scheduled") else "scheduled"
        else:
            teacher_id, status = user["id"], "wish"

        cur.execute("SELECT hdate, string_agg(name, '、') FROM holidays WHERE hdate BETWEEN %s AND %s GROUP BY hdate",
                    (d_from, d_to))
        hol = {str(r[0]): r[1] for r in cur.fetchall()}

        series_id, created, skipped, clash = uuid.uuid4().hex, [], [], 0
        day = t0
        while day <= t1:
            ds = day.strftime("%Y-%m-%d")
            if day.isoweekday() in days:
                if ds in hol:
                    skipped.append({"date": ds, "name": hol[ds]})
                else:
                    cur.execute(
                        """
                        INSERT INTO courses (course_name, teacher_id, room_id, course_date, start_time, end_time, status, series_id)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
                        """,
                        (name, teacher_id, room_id, ds, start, end, status, series_id),
                    )
                    cid = cur.fetchone()[0]
                    created.append(cid)
                    if find_conflicts(cur, cid, teacher_id, room_id, ds, start, end):
                        clash += 1
            day += timedelta(days=1)

        if not created:
            conn.rollback()
            return jsonify({"message": "這段期間內沒有可新增的日期（可能全部是放假日）"}), 400
        conn.commit()
        return jsonify({"message": "已新增", "created": len(created), "skipped": skipped,
                        "conflict_count": clash, "series_id": series_id}), 201
    return db_call(run)


# ---------- 放假日 ----------
@courses_bp.route("/api/holidays", methods=["GET"])
def list_holidays():
    def run(conn, cur):
        if not current_user(cur):
            return jsonify({"message": "請先登入"}), 401
        cur.execute("SELECT id, hdate, name, kind FROM holidays ORDER BY hdate, id")
        return jsonify({"holidays": [
            {"id": r[0], "date": str(r[1]), "name": r[2], "kind": r[3]} for r in cur.fetchall()
        ]}), 200
    return db_call(run)


@courses_bp.route("/api/holidays", methods=["POST"])
def add_holiday():
    """管理員新增學校自訂的放假日（可一次新增一段日期）"""
    def run(conn, cur):
        user = current_user(cur)
        if not user or user["role"] != "Admin":
            return jsonify({"message": "僅管理員可新增放假日"}), 403
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        d_from = valid_date(data.get("start_date") or "")
        d_to = valid_date(data.get("end_date") or "") if data.get("end_date") else d_from
        if not name or not d_from or not d_to:
            return jsonify({"message": "請填寫放假名稱與日期"}), 400
        t0, t1 = datetime.strptime(d_from, "%Y-%m-%d"), datetime.strptime(d_to, "%Y-%m-%d")
        if t1 < t0 or (t1 - t0).days > 120:
            return jsonify({"message": "日期範圍不正確（最長 120 天）"}), 400
        n, day = 0, t0
        while day <= t1:
            cur.execute(
                "INSERT INTO holidays (hdate, name, kind) VALUES (%s, %s, 'school') "
                "ON CONFLICT (hdate, kind) DO UPDATE SET name = EXCLUDED.name",
                (day.strftime("%Y-%m-%d"), name),
            )
            n += 1
            day += timedelta(days=1)
        conn.commit()
        return jsonify({"message": f"已新增 {n} 天放假日", "count": n}), 201
    return db_call(run)


@courses_bp.route("/api/holidays/<int:holiday_id>", methods=["DELETE"])
def delete_holiday(holiday_id):
    def run(conn, cur):
        user = current_user(cur)
        if not user or user["role"] != "Admin":
            return jsonify({"message": "僅管理員可刪除放假日"}), 403
        cur.execute("DELETE FROM holidays WHERE id = %s", (holiday_id,))
        conn.commit()
        return jsonify({"message": "已刪除"}), 200
    return db_call(run)


@courses_bp.route("/api/courses/<int:course_id>/schedule", methods=["POST", "DELETE"])
def schedule_course(course_id):
    """排定（POST）或取消排定（DELETE）。老師只能處理自己的課；排定前會檢查衝突。"""
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        if user["role"] not in ("Admin", "Teacher"):
            return jsonify({"message": "僅老師或管理員可排定課程"}), 403
        cur.execute(
            "SELECT teacher_id, room_id, course_date, start_time, end_time FROM courses WHERE id = %s",
            (course_id,),
        )
        row = cur.fetchone()
        if not row:
            return jsonify({"message": "找不到課程"}), 404
        if user["role"] != "Admin" and row[0] != user["id"]:
            return jsonify({"message": "只能排定自己的課程"}), 403

        if request.method == "DELETE":
            cur.execute("UPDATE courses SET status = 'wish' WHERE id = %s", (course_id,))
            conn.commit()
            return jsonify({"message": "已取消排定"}), 200

        blockers = schedule_blockers(cur, course_id, row[0], row[1], str(row[2]), str(row[3])[:5], str(row[4])[:5])
        if blockers:
            return jsonify({"message": "無法排定：" + "；".join(blockers), "conflicts": blockers}), 409
        cur.execute("UPDATE courses SET status = 'scheduled' WHERE id = %s", (course_id,))
        conn.commit()
        return jsonify({"message": "已排定"}), 200
    return db_call(run)


@courses_bp.route("/api/courses/schedule-batch", methods=["POST"])
def schedule_batch():
    """一鍵排定：老師處理自己所有待排定的課，管理員處理全部。有衝突的跳過並回報原因。"""
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        if user["role"] not in ("Admin", "Teacher"):
            return jsonify({"message": "僅老師或管理員可排定課程"}), 403
        sql = COURSE_SELECT + " WHERE c.status = 'wish'"
        params = ()
        if user["role"] != "Admin":
            sql += " AND c.teacher_id = %s"
            params = (user["id"],)
        cur.execute(sql + " ORDER BY c.course_date, c.start_time", params)
        pending = [row_to_course(r) for r in cur.fetchall()]

        scheduled, skipped = [], []
        for c in pending:  # 依時間先後處理；先排定的會成為後面課程的檢查對象
            blockers = schedule_blockers(
                cur, c["id"], c["teacher_id"], c["room_id"], c["course_date"], c["start_time"], c["end_time"]
            )
            if blockers:
                skipped.append({"id": c["id"], "course_name": c["course_name"], "reason": blockers[0]})
            else:
                cur.execute("UPDATE courses SET status = 'scheduled' WHERE id = %s", (c["id"],))
                scheduled.append(c["id"])
        conn.commit()
        return jsonify({"scheduled": scheduled, "skipped": skipped}), 200
    return db_call(run)


@courses_bp.route("/api/courses/<int:course_id>", methods=["DELETE"])
def delete_course(course_id):
    """刪除課程。?apply=following：同一個每週系列中，這堂與之後的課一起刪除。"""
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        cur.execute("SELECT teacher_id, series_id, course_date, start_time FROM courses WHERE id = %s", (course_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"message": "找不到課程"}), 404
        if user["role"] != "Admin" and row[0] != user["id"]:
            return jsonify({"message": "只能刪除自己的課程"}), 403
        if request.args.get("apply") == "following" and row[1]:
            cur.execute(
                "DELETE FROM courses WHERE series_id = %s AND teacher_id = %s "
                "AND (course_date > %s OR (course_date = %s AND start_time >= %s))",
                (row[1], row[0], row[2], row[2], row[3]),
            )
        else:
            cur.execute("DELETE FROM courses WHERE id = %s", (course_id,))
        n = cur.rowcount
        conn.commit()
        return jsonify({"message": f"已刪除 {n} 堂課程", "deleted": n}), 200
    return db_call(run)


@courses_bp.route("/api/courses/conflicts", methods=["GET"])
def list_conflicts():
    """列出時間衝突的課程（同教室、同老師、與已核准借用）。所有登入者皆可查詢，供日曆標紅色用。"""
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401

        items = []
        # 課程 vs 課程
        cur.execute(
            """
            SELECT a.id, a.course_name, b.id, b.course_name, a.course_date,
                   a.start_time, a.end_time, b.start_time, b.end_time,
                   (a.room_id IS NOT NULL AND a.room_id = b.room_id) AS same_room,
                   (a.teacher_id = b.teacher_id) AS same_teacher, r.room_code
            FROM courses a
            JOIN courses b ON a.id < b.id AND a.course_date = b.course_date
                 AND a.start_time < b.end_time AND b.start_time < a.end_time
            LEFT JOIN rooms r ON a.room_id = r.id
            WHERE (a.room_id IS NOT NULL AND a.room_id = b.room_id)
               OR a.teacher_id = b.teacher_id
            ORDER BY a.course_date, a.start_time
            """
        )
        for r in cur.fetchall():
            reason = []
            if r[9]:
                reason.append(f"同教室 {r[11]}")
            if r[10]:
                reason.append("同一位老師")
            items.append({
                "kind": "course",
                "course_ids": [r[0], r[2]],
                "description": f"「{r[1]}」與「{r[3]}」",
                "date": str(r[4]),
                "time": f"{str(r[5])[:5]}–{str(r[6])[:5]} / {str(r[7])[:5]}–{str(r[8])[:5]}",
                "reason": "、".join(reason),
            })
        # 課程 vs 已核准借用
        cur.execute(
            """
            SELECT c.id, c.course_name, c.course_date, c.start_time, c.end_time, r.room_code
            FROM courses c
            JOIN bookings b ON b.room_id = c.room_id AND b.booking_date = c.course_date
                 AND b.status = 'approved'
                 AND b.start_time < c.end_time AND c.start_time < b.end_time
            JOIN rooms r ON c.room_id = r.id
            ORDER BY c.course_date, c.start_time
            """
        )
        for r in cur.fetchall():
            items.append({
                "kind": "booking",
                "course_ids": [r[0]],
                "description": f"「{r[1]}」與空間借用",
                "date": str(r[2]),
                "time": f"{str(r[3])[:5]}–{str(r[4])[:5]}",
                "reason": f"{r[5]} 已有核准的借用",
            })
        return jsonify({"conflicts": items}), 200
    return db_call(run)


# ---------- 學生選課 / 追蹤 ----------
def student_course(cur, course_id):
    """驗證登入者是學生且課程存在。回傳 (user, (課名, 老師id), 錯誤回應)"""
    user = current_user(cur)
    if not user:
        return None, None, (jsonify({"message": "請先登入"}), 401)
    if user["role"] != "User":
        return None, None, (jsonify({"message": "僅學生可選課"}), 403)
    cur.execute("SELECT course_name, teacher_id, status FROM courses WHERE id = %s", (course_id,))
    row = cur.fetchone()
    if not row:
        return None, None, (jsonify({"message": "找不到課程"}), 404)
    if row[2] != "scheduled":
        return None, None, (jsonify({"message": "這門課老師還沒排定，暫時不能選"}), 400)
    return user, row, None


@courses_bp.route("/api/selections", methods=["GET"])
def get_selections():
    """我選的單堂課，以及我追蹤的整門課"""
    def run(conn, cur):
        user = current_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        cur.execute("SELECT course_id FROM course_selections WHERE user_id = %s", (user["id"],))
        selected = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT course_name, teacher_id FROM course_follows WHERE user_id = %s", (user["id"],))
        follows = [{"course_name": r[0], "teacher_id": r[1]} for r in cur.fetchall()]
        return jsonify({"selected": selected, "follows": follows}), 200
    return db_call(run)


@courses_bp.route("/api/courses/<int:course_id>/select", methods=["POST"])
def select_course(course_id):
    def run(conn, cur):
        user, _, err = student_course(cur, course_id)
        if err:
            return err
        cur.execute(
            "INSERT INTO course_selections (user_id, course_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (user["id"], course_id),
        )
        conn.commit()
        return jsonify({"message": "已加入我的課表"}), 200
    return db_call(run)


@courses_bp.route("/api/courses/<int:course_id>/select", methods=["DELETE"])
def unselect_course(course_id):
    def run(conn, cur):
        user, _, err = student_course(cur, course_id)
        if err:
            return err
        cur.execute(
            "DELETE FROM course_selections WHERE user_id = %s AND course_id = %s",
            (user["id"], course_id),
        )
        conn.commit()
        return jsonify({"message": "已退選"}), 200
    return db_call(run)


@courses_bp.route("/api/courses/<int:course_id>/follow", methods=["POST"])
def follow_course(course_id):
    """追蹤整門課：同課名、同老師的所有場次（含日後新增）都會進我的課表"""
    def run(conn, cur):
        user, row, err = student_course(cur, course_id)
        if err:
            return err
        cur.execute(
            "INSERT INTO course_follows (user_id, course_name, teacher_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (user["id"], row[0], row[1]),
        )
        # 選整門課之後，先前單堂加入的紀錄就多餘了，一併清掉，退選時才會整門退乾淨
        cur.execute(
            "DELETE FROM course_selections WHERE user_id = %s AND course_id IN "
            "(SELECT id FROM courses WHERE course_name = %s AND teacher_id = %s)",
            (user["id"], row[0], row[1]),
        )
        conn.commit()
        return jsonify({"message": "已選整門課"}), 200
    return db_call(run)


@courses_bp.route("/api/courses/<int:course_id>/follow", methods=["DELETE"])
def unfollow_course(course_id):
    def run(conn, cur):
        user, row, err = student_course(cur, course_id)
        if err:
            return err
        cur.execute(
            "DELETE FROM course_follows WHERE user_id = %s AND course_name = %s AND teacher_id = %s",
            (user["id"], row[0], row[1]),
        )
        # 整門課退選：連同單堂加入的紀錄一起清掉
        cur.execute(
            "DELETE FROM course_selections WHERE user_id = %s AND course_id IN "
            "(SELECT id FROM courses WHERE course_name = %s AND teacher_id = %s)",
            (user["id"], row[0], row[1]),
        )
        conn.commit()
        return jsonify({"message": "已退選整門課"}), 200
    return db_call(run)
