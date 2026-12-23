import uuid
from collections import defaultdict
from datetime import datetime, time as dtime, timedelta
from flask import Blueprint, request, jsonify
from psycopg2.extras import execute_values
from db import get_conn

courses_bp = Blueprint("courses", __name__)

# 週日曆顯示的時間範圍（前端 slotMinTime / slotMaxTime 也是這兩個值）。
# 超出這個範圍的課在週日曆上會「看不到」，所以直接在後端擋掉。
COURSE_DAY_START = dtime(7, 0)
COURSE_DAY_END = dtime(22, 0)


def parse_course_times(start_str, end_str):
    """解析並驗證上課時間。課程只能在「同一天」內：結束時間必須晚於開始時間。

    回傳 (start_time, end_time, 錯誤訊息)；驗證通過時錯誤訊息為 None。
    """
    try:
        t_start = datetime.strptime((start_str or "").strip()[:5], "%H:%M").time()
        t_end = datetime.strptime((end_str or "").strip()[:5], "%H:%M").time()
    except ValueError:
        return None, None, "日期或時間格式錯誤"
    if t_end <= t_start:
        return None, None, "課程不能跨日：結束時間必須晚於開始時間（同一天內）"
    if t_start < COURSE_DAY_START or t_end > COURSE_DAY_END:
        return None, None, "上課時間必須在 07:00–22:00 之間"
    return t_start, t_end, None


def holiday_names_by_date(cur, dates):
    """回傳 {日期: [放假名稱, ...]}，只包含真的是放假日的日期。"""
    dates = list(set(dates))
    if not dates:
        return {}
    cur.execute("SELECT hdate, name FROM holidays WHERE hdate = ANY(%s) ORDER BY hdate, id", (dates,))
    out = defaultdict(list)
    for d, name in cur.fetchall():
        out[d].append(name)
    return out


def holiday_conflict_response(hmap):
    """要求前端彈窗確認的回應（HTTP 409）。使用者確認後前端會帶 confirm_holiday: true 重送。"""
    items = [
        {"date": d.strftime("%Y-%m-%d"), "names": names}
        for d, names in sorted(hmap.items())
    ]
    label = "、".join(f"{i['date']} {'/'.join(i['names'])}" for i in items[:3])
    if len(items) > 3:
        label += f" 等 {len(items)} 天"
    return jsonify({
        "code": "holiday",
        "message": f"{label} 是放假日，確定要在這天排課嗎？",
        "holidays": items,
    }), 409


def get_verified_user(cur):
    """從請求標頭 X-User-Id 取得目前操作者資訊，並確認帳號已通過審核"""
    user_id = request.headers.get("X-User-Id")
    if not user_id or not str(user_id).isdigit():
        return None
    cur.execute(
        """
        SELECT u.id, u.username, u.role_id, r.name, u.status
        FROM users u
        LEFT JOIN roles r ON u.role_id = r.id
        WHERE u.id = %s
        """,
        (int(user_id),),
    )
    row = cur.fetchone()
    if not row or row[4] != "approved":
        return None
    return {
        "id": row[0],
        "username": row[1],
        "role_id": row[2],
        "role": row[3] or "User",
        "status": row[4],
        "is_admin": row[2] == 1,
        "is_teacher": row[2] == 2,
    }


def format_room_label(room_code, room_name):
    code = (room_code or "").strip()
    name = (room_name or "").strip()
    if not code and not name:
        return "未指定教室"
    if not name or code == name:
        return code
    if not code:
        return name
    return f"{code} {name}"


def detect_all_conflicts(cur):
    """掃描全院所有課程的時間衝突（同教室重疊、同老師衝堂、與已核准空間借用衝突）

    效能：先依日期分組、依開始時間排序，只比較「同一天且時間有重疊」的課，
    不再是全部課程兩兩比較（O(n²)）。
    """
    cur.execute(
        """
        SELECT c.id, c.course_name, c.teacher_id, u.username,
               c.room_id, r.room_code, r.name,
               c.course_date, c.start_time, c.end_time, c.status
        FROM active_courses c
        JOIN users u ON c.teacher_id = u.id
        LEFT JOIN rooms r ON c.room_id = r.id
        ORDER BY c.course_date ASC, c.start_time ASC, c.id ASC
        """
    )
    rows = cur.fetchall()
    conflicts = []

    by_date = defaultdict(list)
    for row in rows:
        by_date[row[7]].append(row)  # rows 已排序，所以每一天內也已依開始時間排序

    for day_rows in by_date.values():
        n = len(day_rows)
        for i in range(n):
            a = day_rows[i]
            for j in range(i + 1, n):
                b = day_rows[j]
                if b[8] >= a[9]:  # 之後的課都更晚開始，不可能再與 a 重疊
                    break
                if not (a[8] < b[9] and b[8] < a[9]):  # 時間未重疊（含異常資料）
                    continue

                date_str = a[7].strftime("%Y-%m-%d")
                time_str = f"{max(a[8], b[8]).strftime('%H:%M')}–{min(a[9], b[9]).strftime('%H:%M')}"

                # 1. 同教室衝突
                if a[4] is not None and a[4] == b[4]:
                    room_label = format_room_label(a[5], a[6])
                    conflicts.append({
                        "course_ids": [a[0], b[0]],
                        "description": f"教室衝堂：{a[1]} vs {b[1]}",
                        "date": date_str,
                        "time": time_str,
                        "reason": f"教室「{room_label}」同時段被「{a[1]}」（{a[3]}）與「{b[1]}」（{b[3]}）重複使用",
                    })

                # 2. 同教師衝堂
                if a[2] == b[2]:
                    conflicts.append({
                        "course_ids": [a[0], b[0]],
                        "description": f"教師衝堂：{a[1]} vs {b[1]}",
                        "date": date_str,
                        "time": time_str,
                        "reason": f"授課教師「{a[3]}」同時段排有「{a[1]}」與「{b[1]}」",
                    })

    # 3. 檢查課程與已核准空間借用（bookings）衝突（以 教室+日期 建索引）
    cur.execute(
        """
        SELECT b.id, b.room_id, b.booking_date, b.start_time, b.end_time, b.purpose
        FROM bookings b
        WHERE b.status = 'approved'
        """
    )
    bookings_by_key = defaultdict(list)
    for bk in cur.fetchall():
        bookings_by_key[(bk[1], bk[2])].append(bk)
    for c in rows:
        if c[4] is None:
            continue
        for bk in bookings_by_key.get((c[4], c[7]), ()):
            if c[8] < bk[4] and bk[3] < c[9]:
                room_label = format_room_label(c[5], c[6])
                date_str = c[7].strftime("%Y-%m-%d")
                time_str = f"{c[8].strftime('%H:%M')}–{c[9].strftime('%H:%M')}"
                conflicts.append({
                    "course_ids": [c[0]],
                    "description": f"空間借用衝突：{c[1]}",
                    "date": date_str,
                    "time": time_str,
                    "reason": f"教室「{room_label}」此時段已有已核准的場地借用（{bk[5] or '活動借用'}）",
                })

    return conflicts


# ==========================================
# 1. 取得教師清單與資源
# ==========================================
@courses_bp.route("/api/teachers", methods=["GET"])
def list_teachers():
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, username, email
            FROM users
            WHERE role_id IN (1, 2) AND status = 'approved'
            ORDER BY role_id DESC, username ASC
            """
        )
        teachers = [{"id": r[0], "username": r[1], "email": r[2]} for r in cur.fetchall()]
        return jsonify({"teachers": teachers})
    finally:
        cur.close()
        conn.close()


@courses_bp.route("/api/courses/resources", methods=["GET"])
def get_course_resources():
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, room_code, name, department, floor, capacity
            FROM rooms
            WHERE is_bookable = TRUE
            ORDER BY floor ASC, room_code ASC
            """
        )
        rooms = [
            {
                "id": r[0],
                "room_code": r[1],
                "name": r[2],
                "display_name": format_room_label(r[1], r[2]),
                "department": r[3] or "管理學院",
                "floor": r[4] or "",
                "capacity": r[5] or 0,
            }
            for r in cur.fetchall()
        ]
        cur.execute(
            """
            SELECT id, username, email
            FROM users
            WHERE role_id IN (1, 2) AND status = 'approved'
            ORDER BY role_id DESC, username ASC
            """
        )
        teachers = [{"id": t[0], "username": t[1], "email": t[2]} for t in cur.fetchall()]
        return jsonify({"rooms": rooms, "teachers": teachers})
    finally:
        cur.close()
        conn.close()


# ==========================================
# 2. 查詢課程列表與時間衝突清單
# ==========================================
@courses_bp.route("/api/courses", methods=["GET"])
def list_courses():
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user:
            return jsonify({"message": "請先登入已通過審核的帳號"}), 401

        cur.execute(
            """
            SELECT c.id, c.course_name, c.teacher_id, u.username AS teacher_name,
                   c.room_id, r.room_code, r.name AS room_name,
                   c.course_date, c.start_time, c.end_time,
                   c.status, c.series_id
            FROM active_courses c
            JOIN users u ON c.teacher_id = u.id
            LEFT JOIN rooms r ON c.room_id = r.id
            ORDER BY c.course_date ASC, c.start_time ASC, c.id ASC
            """
        )

        courses = []
        for row in cur.fetchall():
            # 學生只看得到已排定（scheduled）的課程
            if user["role_id"] == 3 and row[10] != "scheduled":
                continue
            courses.append({
                "id": row[0],
                "course_name": row[1],
                "teacher_id": row[2],
                "teacher_name": row[3],
                "room_id": row[4],
                "room_code": format_room_label(row[5], row[6]) if row[4] else "",
                "course_date": row[7].strftime("%Y-%m-%d"),
                "start_time": row[8].strftime("%H:%M"),
                "end_time": row[9].strftime("%H:%M"),
                "status": row[10],
                "series_id": row[11] or "",
            })

        return jsonify({"courses": courses})
    finally:
        cur.close()
        conn.close()


@courses_bp.route("/api/courses/conflicts", methods=["GET"])
def get_course_conflicts():
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        conflicts = detect_all_conflicts(cur)
        return jsonify({"conflicts": conflicts})
    finally:
        cur.close()
        conn.close()


# ==========================================
# 3. 新增單堂課程
# ==========================================
@courses_bp.route("/api/courses", methods=["POST"])
def create_course():
    data = request.get_json(silent=True) or {}
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or user["role_id"] not in (1, 2):
            return jsonify({"message": "僅限教師或管理員登記排課"}), 403

        course_name = (data.get("course_name") or "").strip()
        course_date_str = (data.get("course_date") or "").strip()
        start_time_str = (data.get("start_time") or "").strip()
        end_time_str = (data.get("end_time") or "").strip()
        raw_room_id = data.get("room_id")
        room_id = int(raw_room_id) if (raw_room_id not in (None, "", 0, "0")) else None

        teacher_id = int(data.get("teacher_id")) if (user["is_admin"] and data.get("teacher_id")) else user["id"]
        status = data.get("status") if (user["is_admin"] and data.get("status") in ("scheduled", "wish")) else ("scheduled" if user["is_admin"] else "wish")

        if not course_name or not course_date_str or not start_time_str or not end_time_str:
            return jsonify({"message": "課程名稱、日期、開始與結束時間皆為必填"}), 400

        try:
            cdate = datetime.strptime(course_date_str, "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"message": "日期或時間格式錯誤"}), 400
        t_start, t_end, err = parse_course_times(start_time_str, end_time_str)
        if err:
            return jsonify({"message": err}), 400

        # 放假日不會自動排課；若真的要在放假日上課，使用者必須明確確認（前端會彈窗）
        hmap = holiday_names_by_date(cur, [cdate])
        if hmap and not data.get("confirm_holiday"):
            return holiday_conflict_response(hmap)

        cur.execute(
            """
            INSERT INTO courses (course_name, teacher_id, room_id, course_date, start_time, end_time, status, holiday_ok)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (course_name, teacher_id, room_id, cdate, t_start, t_end, status, bool(hmap)),
        )
        new_id = cur.fetchone()[0]
        conn.commit()

        # 與現有課程衝突（作為提醒回傳）
        hols = hmap.get(cdate, [])
        all_conf = detect_all_conflicts(cur)
        my_conf = [{"message": x["reason"]} for x in all_conf if new_id in x["course_ids"]]

        return jsonify({
            "message": "課程已新增",
            "id": new_id,
            "conflicts": my_conf,
            "holidays": hols,
        }), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"新增失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 4. 修改課程（支援 Drag & Drop 拖拉與系列批次更新）
# ==========================================
@courses_bp.route("/api/courses/<int:course_id>", methods=["PUT"])
def update_course(course_id):
    data = request.get_json(silent=True) or {}
    apply_scope = data.get("apply", "one")  # "one" 或 "following"
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or user["role_id"] not in (1, 2):
            return jsonify({"message": "權限不足"}), 403

        cur.execute(
            """
            SELECT id, course_name, teacher_id, room_id, course_date, start_time, end_time, status, series_id
            FROM courses WHERE id = %s
            """,
            (course_id,),
        )
        orig = cur.fetchone()
        if not orig:
            return jsonify({"message": "找不到該筆課程"}), 404

        if not user["is_admin"] and orig[2] != user["id"]:
            return jsonify({"message": "教師只能修改自己的課程"}), 403

        new_name = (data.get("course_name") or orig[1]).strip()
        new_date_str = data.get("course_date") or orig[4].strftime("%Y-%m-%d")
        new_start = (data.get("start_time") or orig[5].strftime("%H:%M"))[:5]
        new_end = (data.get("end_time") or orig[6].strftime("%H:%M"))[:5]
        raw_room = data.get("room_id") if "room_id" in data else orig[3]
        new_room = int(raw_room) if (raw_room not in (None, "", 0, "0")) else None
        new_teacher = int(data.get("teacher_id")) if (user["is_admin"] and data.get("teacher_id")) else orig[2]
        new_status = data.get("status") if (user["is_admin"] and data.get("status") in ("scheduled", "wish")) else orig[7]

        try:
            new_date = datetime.strptime(new_date_str, "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"message": "日期或時間格式錯誤"}), 400
        t_start, t_end, err = parse_course_times(new_start, new_end)
        if err:
            return jsonify({"message": err}), 400

        date_delta = new_date - orig[4]

        if apply_scope == "following" and orig[8]:
            cur.execute(
                """
                SELECT id, course_date FROM courses
                WHERE series_id = %s AND (course_date > %s OR (course_date = %s AND start_time >= %s))
                ORDER BY course_date ASC
                """,
                (orig[8], orig[4], orig[4], orig[5]),
            )
            targets = cur.fetchall()
        else:
            targets = [(orig[0], orig[4])]

        plan = [(tid, new_date if tid == orig[0] else (old_d + date_delta), old_d) for tid, old_d in targets]

        # 只有「被搬到放假日」的課才需要確認；原本就在放假日、這次只是改名稱／教室的不擋
        moved_to = [d for _, d, old_d in plan if d != old_d]
        hmap = holiday_names_by_date(cur, moved_to)
        if hmap and not data.get("confirm_holiday"):
            return holiday_conflict_response(hmap)

        updated_ids = []
        hol_names = []
        all_hmap = holiday_names_by_date(cur, [d for _, d, _ in plan])
        for tid, target_d, _old in plan:
            cur.execute(
                """
                UPDATE courses
                SET course_name = %s, teacher_id = %s, room_id = %s,
                    course_date = %s, start_time = %s, end_time = %s, status = %s,
                    holiday_ok = CASE WHEN course_date = %s THEN holiday_ok ELSE %s END
                WHERE id = %s
                """,
                (new_name, new_teacher, new_room, target_d, t_start, t_end, new_status,
                 target_d, target_d in hmap, tid),
            )
            updated_ids.append(tid)
            for h in all_hmap.get(target_d, []):
                hol_names.append(f"{target_d.strftime('%m-%d')} {h}")

        conn.commit()

        all_conf = detect_all_conflicts(cur)
        my_conf = [{"message": x["reason"]} for x in all_conf if any(uid in x["course_ids"] for uid in updated_ids)]

        return jsonify({
            "message": "課程已更新",
            "updated": len(updated_ids),
            "conflicts": my_conf,
            "holidays": hol_names,
        })
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"更新失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 5. 一鍵新增每週固定課程（自動略過放假日）
# ==========================================
@courses_bp.route("/api/courses/recurring", methods=["POST"])
def create_recurring_courses():
    data = request.get_json(silent=True) or {}
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or user["role_id"] not in (1, 2):
            return jsonify({"message": "僅限教師或管理員新增課程"}), 403

        course_name = (data.get("course_name") or "").strip()
        weekdays = data.get("weekdays") or []  # 1=週一 ... 7=週日
        start_time_str = (data.get("start_time") or "").strip()[:5]
        end_time_str = (data.get("end_time") or "").strip()[:5]
        from_str = (data.get("from_date") or "").strip()
        to_str = (data.get("to_date") or "").strip()
        raw_room = data.get("room_id")
        room_id = int(raw_room) if (raw_room not in (None, "", 0, "0")) else None
        teacher_id = int(data.get("teacher_id")) if (user["is_admin"] and data.get("teacher_id")) else user["id"]
        status = data.get("status") if (user["is_admin"] and data.get("status") in ("scheduled", "wish")) else ("scheduled" if user["is_admin"] else "wish")

        if not course_name or not weekdays or not from_str or not to_str or not start_time_str or not end_time_str:
            return jsonify({"message": "請完整填寫課程名稱、上課星期、起訖日期與時間"}), 400

        try:
            d_from = datetime.strptime(from_str, "%Y-%m-%d").date()
            d_to = datetime.strptime(to_str, "%Y-%m-%d").date()
            weekdays = {int(w) for w in weekdays}
        except (ValueError, TypeError):
            return jsonify({"message": "日期、星期或時間格式錯誤"}), 400
        if d_to < d_from:
            return jsonify({"message": "結束日期不可早於開始日期"}), 400
        t_start, t_end, err = parse_course_times(start_time_str, end_time_str)
        if err:
            return jsonify({"message": err}), 400

        # 範圍內的放假日（國定假日＋學校自訂）一律略過
        cur.execute("SELECT hdate FROM holidays WHERE hdate BETWEEN %s AND %s", (d_from, d_to))
        holiday_dates = {r[0] for r in cur.fetchall()}

        series_id = str(uuid.uuid4())
        skipped = []
        to_create = []
        cur_d = d_from
        while cur_d <= d_to and len(to_create) < 200:
            if cur_d.isoweekday() in weekdays:
                if cur_d in holiday_dates:
                    skipped.append(cur_d.strftime("%Y-%m-%d"))
                else:
                    to_create.append(cur_d)
            cur_d += timedelta(days=1)

        if not to_create:
            return jsonify({"message": "所選範圍內無可建立之上課日（可能皆為放假日）"}), 400

        # 一次寫入全部（原本是一堂一個 INSERT）
        inserted = execute_values(
            cur,
            """
            INSERT INTO courses (course_name, teacher_id, room_id, course_date, start_time, end_time, status, series_id)
            VALUES %s RETURNING id
            """,
            [(course_name, teacher_id, room_id, d, t_start, t_end, status, series_id) for d in to_create],
            fetch=True,
        )
        created_ids = [r[0] for r in inserted]
        conn.commit()
        all_conf = detect_all_conflicts(cur)
        conflict_count = sum(1 for cid in created_ids if any(cid in x["course_ids"] for x in all_conf))

        return jsonify({
            "created": len(created_ids),
            "skipped": skipped,
            "conflict_count": conflict_count,
        }), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"批次建立失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 6. 刪除課程（支援單堂或之後所有系列課程）
# ==========================================
@courses_bp.route("/api/courses/<int:course_id>", methods=["DELETE"])
def delete_course(course_id):
    apply_scope = request.args.get("apply", "one")
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or user["role_id"] not in (1, 2):
            return jsonify({"message": "權限不足"}), 403

        cur.execute("SELECT teacher_id, course_date, start_time, series_id FROM courses WHERE id = %s", (course_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"message": "找不到該筆課程"}), 404

        if not user["is_admin"] and row[0] != user["id"]:
            return jsonify({"message": "教師只能刪除自己的課程"}), 403

        if apply_scope == "following" and row[3]:
            cur.execute(
                """
                DELETE FROM courses
                WHERE series_id = %s AND (course_date > %s OR (course_date = %s AND start_time >= %s))
                """,
                (row[3], row[1], row[1], row[2]),
            )
            deleted_cnt = cur.rowcount
            conn.commit()
            return jsonify({"message": f"已刪除這堂與之後共 {deleted_cnt} 堂課程"})
        else:
            cur.execute("DELETE FROM courses WHERE id = %s", (course_id,))
            conn.commit()
            return jsonify({"message": "課程已刪除"})
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"刪除失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 7. 排定 / 取消排定（單堂與一鍵排定）
# ==========================================
@courses_bp.route("/api/courses/<int:course_id>/schedule", methods=["POST", "DELETE"])
def toggle_schedule_course(course_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or user["role_id"] not in (1, 2):
            return jsonify({"message": "權限不足"}), 403

        cur.execute("SELECT teacher_id FROM courses WHERE id = %s", (course_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"message": "找不到課程"}), 404
        if not user["is_admin"] and row[0] != user["id"]:
            return jsonify({"message": "教師只能調整自己的課程狀態"}), 403

        new_status = "scheduled" if request.method == "POST" else "wish"
        if new_status == "scheduled":
            all_conf = detect_all_conflicts(cur)
            clash = next((x for x in all_conf if course_id in x["course_ids"]), None)
            if clash:
                return jsonify({"message": f"無法排定：{clash['reason']}"}), 409

        cur.execute("UPDATE courses SET status = %s WHERE id = %s", (new_status, course_id))
        conn.commit()
        return jsonify({"message": "狀態已更新"})
    finally:
        cur.close()
        conn.close()


@courses_bp.route("/api/courses/schedule-batch", methods=["POST"])
def schedule_batch():
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or user["role_id"] not in (1, 2):
            return jsonify({"message": "權限不足"}), 403

        if user["is_admin"]:
            cur.execute("SELECT id, course_name FROM active_courses WHERE status = 'wish'")
        else:
            cur.execute("SELECT id, course_name FROM active_courses WHERE status = 'wish' AND teacher_id = %s", (user["id"],))
        wishes = cur.fetchall()

        all_conf = detect_all_conflicts(cur)
        scheduled = []
        skipped = []

        for cid, cname in wishes:
            clash = next((x for x in all_conf if cid in x["course_ids"]), None)
            if clash:
                skipped.append({"id": cid, "course_name": cname, "reason": clash["reason"]})
            else:
                cur.execute("UPDATE courses SET status = 'scheduled' WHERE id = %s", (cid,))
                scheduled.append(cid)

        conn.commit()
        return jsonify({"scheduled": scheduled, "skipped": skipped})
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"批次排定失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 8. 學生選課 / 追蹤整門課
# ==========================================
@courses_bp.route("/api/selections", methods=["GET"])
def get_selections():
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        cur.execute("SELECT course_id FROM course_selections WHERE user_id = %s", (user["id"],))
        selected = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT course_name, teacher_id FROM course_follows WHERE user_id = %s", (user["id"],))
        follows = [{"course_name": r[0], "teacher_id": r[1]} for r in cur.fetchall()]
        return jsonify({"selected": selected, "follows": follows})
    finally:
        cur.close()
        conn.close()


@courses_bp.route("/api/courses/<int:course_id>/select", methods=["POST", "DELETE"])
def select_single_course(course_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        if request.method == "POST":
            cur.execute(
                "INSERT INTO course_selections (user_id, course_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (user["id"], course_id),
            )
        else:
            cur.execute("DELETE FROM course_selections WHERE user_id = %s AND course_id = %s", (user["id"], course_id))
        conn.commit()
        return jsonify({"message": "已更新選課"})
    finally:
        cur.close()
        conn.close()


@courses_bp.route("/api/courses/<int:course_id>/follow", methods=["POST", "DELETE"])
def follow_whole_course(course_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user:
            return jsonify({"message": "請先登入"}), 401
        cur.execute("SELECT course_name, teacher_id FROM courses WHERE id = %s", (course_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"message": "找不到課程"}), 404
        if request.method == "POST":
            cur.execute(
                "INSERT INTO course_follows (user_id, course_name, teacher_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (user["id"], row[0], row[1]),
            )
        else:
            cur.execute(
                "DELETE FROM course_follows WHERE user_id = %s AND course_name = %s AND teacher_id = %s",
                (user["id"], row[0], row[1]),
            )
        conn.commit()
        return jsonify({"message": "已更新整門課追蹤狀態"})
    finally:
        cur.close()
        conn.close()


# ==========================================
# 9. 放假日查詢與管理員維護
# ==========================================
@courses_bp.route("/api/holidays", methods=["GET"])
def list_holidays():
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("SELECT id, hdate, name, kind FROM holidays ORDER BY hdate ASC")
        return jsonify({
            "holidays": [
                {
                    "id": r[0],
                    "date": r[1].strftime("%Y-%m-%d"),
                    "name": r[2],
                    "kind": r[3],
                }
                for r in cur.fetchall()
            ]
        })
    finally:
        cur.close()
        conn.close()


@courses_bp.route("/api/holidays", methods=["POST"])
def add_holiday():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    start_str = (data.get("start_date") or data.get("hdate") or "").strip()
    end_str = (data.get("end_date") or start_str).strip()

    if not start_str or not name:
        return jsonify({"message": "請填寫放假名稱與開始日期"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"message": "僅限管理員新增放假日"}), 403

        d_start = datetime.strptime(start_str, "%Y-%m-%d").date()
        d_end = datetime.strptime(end_str, "%Y-%m-%d").date()
        if d_end < d_start:
            return jsonify({"message": "結束日期不可早於開始日期"}), 400

        cur_d = d_start
        cnt = 0
        while cur_d <= d_end and cnt < 60:
            cur.execute(
                """
                INSERT INTO holidays (hdate, name, kind)
                VALUES (%s, %s, 'school')
                ON CONFLICT (hdate, kind) DO UPDATE SET name = EXCLUDED.name
                """,
                (cur_d, name),
            )
            cur_d += timedelta(days=1)
            cnt += 1

        conn.commit()
        return jsonify({"message": f"已新增 {cnt} 天放假日：{name}"}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"新增失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


@courses_bp.route("/api/holidays/<int:holiday_id>", methods=["DELETE"])
def delete_holiday(holiday_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"message": "僅限管理員刪除放假日"}), 403

        cur.execute("DELETE FROM holidays WHERE id = %s", (holiday_id,))
        conn.commit()
        return jsonify({"message": "已刪除該筆放假日"})
    except Exception as e:
        conn.rollback()
        return jsonify({"message": f"刪除失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()