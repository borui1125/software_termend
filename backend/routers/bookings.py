from datetime import datetime
from flask import Blueprint, jsonify, request
from db import get_conn

bookings_bp = Blueprint("bookings", __name__)


def _get_current_user(cur):
    raw_id = request.headers.get("X-User-Id")
    if not raw_id or not str(raw_id).isdigit():
        return None
    cur.execute(
        "SELECT id, username, role_id, status FROM users WHERE id = %s",
        (int(raw_id),),
    )
    row = cur.fetchone()
    if not row or row[3] != "approved":
        return None
    return {
        "id": row[0],
        "username": row[1],
        "role_id": row[2],
        "is_admin": row[2] == 1,
    }


def _fmt_time(val):
    if hasattr(val, "strftime"):
        return val.strftime("%H:%M")
    return str(val)[:5]


def _fmt_date(val):
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    return str(val)[:10]


def _fmt_ts(val):
    if not val:
        return None
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d %H:%M")
    return str(val)[:16]


def _format_room_label(room_code, room_name):
    code = (room_code or "").strip()
    name = (room_name or "").strip()
    if not code and not name:
        return "僅借用器材（不佔用教室）"
    if not name or code == name:
        return code
    if not code:
        return name
    return f"{code} {name}"


# ==========================================
# 1. 取得可借用教室與器材清單（對接 bookings.html）
# ==========================================
@bookings_bp.route("/api/bookings/resources", methods=["GET"])
def get_booking_resources():
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, room_code, name, department, floor, capacity, equipment, image_url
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
                "display_name": _format_room_label(r[1], r[2]),
                "department": r[3] or "管理學院",
                "floor": r[4] or "",
                "capacity": r[5] or 0,
                "equipment": r[6] or "",
                "image_url": r[7] or None,
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            """
            SELECT id, name, total_quantity
            FROM items
            ORDER BY id ASC
            """
        )
        items = [
            {
                "id": it[0],
                "name": it[1],
                "total_quantity": it[2] or 0,
                "is_key": "鑰匙" in (it[1] or ""),
            }
            for it in cur.fetchall()
        ]

        # 預設每間教室皆可隨借非鑰匙類器材（若資料庫有 room_items 關聯表可在此擴充）
        key_ids = [it["id"] for it in items if it["is_key"]]
        cur.execute("SELECT room_id, item_id FROM room_items")
        room_item_map = {str(r["id"]): [] for r in rooms}
        for r_id, it_id in cur.fetchall():
            if it_id not in key_ids and str(r_id) in room_item_map:
                room_item_map[str(r_id)].append(it_id)

        return jsonify({
            "rooms": rooms,
            "items": items,
            "room_item_map": room_item_map,
        })
    finally:
        cur.close()
        conn.close()


# ==========================================
# 2. 查詢單日教室佔用狀況（整合借用單 + 正式排課）
# ==========================================
@bookings_bp.route("/api/bookings/availability", methods=["GET"])
def get_room_availability():
    date_str = request.args.get("date")
    room_id = request.args.get("room_id")

    if not date_str or not room_id:
        return jsonify({"occupied": []})

    conn = get_conn()
    cur = conn.cursor()
    try:
        occupied = []

        # (A) 該日已申請或已核准的空間借用
        cur.execute(
            """
            SELECT b.start_time, b.end_time, b.purpose, b.status, u.username
            FROM bookings b
            JOIN users u ON b.user_id = u.id
            WHERE b.room_id = %s
              AND b.booking_date = %s
              AND LOWER(b.status) IN ('pending', 'approved')
            ORDER BY b.start_time ASC
            """,
            (int(room_id), date_str),
        )
        for r in cur.fetchall():
            st = "已核准" if (r[3] or "").lower() == "approved" else "審核中"
            occupied.append({
                "start_time": _fmt_time(r[0]),
                "end_time": _fmt_time(r[1]),
                "title": f"[{st}] {r[2] or '空間借用'}（{r[4]}）",
            })

        # (B) 【跨模組整合】該日排課模組已排定的正式課程
        cur.execute(
            """
            SELECT c.start_time, c.end_time, c.course_name, u.username
            FROM active_courses c
            JOIN users u ON c.teacher_id = u.id
            WHERE c.room_id = %s
              AND c.course_date = %s
              AND c.status = 'scheduled'
            ORDER BY c.start_time ASC
            """,
            (int(room_id), date_str),
        )
        for c in cur.fetchall():
            occupied.append({
                "start_time": _fmt_time(c[0]),
                "end_time": _fmt_time(c[1]),
                "title": f"[正式課程] {c[2]}（{c[3]} 老師）",
            })

        occupied.sort(key=lambda x: x["start_time"])
        return jsonify({"occupied": occupied})
    finally:
        cur.close()
        conn.close()


# ==========================================
# 2-1. 查詢指定日期與時段各器材的即時剩餘庫存
# ==========================================
@bookings_bp.route("/api/bookings/items-availability", methods=["GET"])
def get_items_availability():
    date_str = (request.args.get("date") or "").strip()
    start_time = (request.args.get("start_time") or "").strip()[:5]
    end_time = (request.args.get("end_time") or "").strip()[:5]

    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute("SELECT id, name, total_quantity FROM items ORDER BY id ASC")
        raw_items = cur.fetchall()

        has_valid_range = bool(date_str and start_time and end_time and start_time < end_time)
        availability = {}

        for item_id, name, total_qty in raw_items:
            total = int(total_qty or 0)
            occupied = 0
            if has_valid_range:
                cur.execute(
                    """
                    SELECT COALESCE(SUM(bi.quantity), 0)
                    FROM booking_items bi
                    JOIN bookings b ON bi.booking_id = b.id
                    WHERE bi.item_id = %s
                      AND b.booking_date = %s
                      AND LOWER(b.status) IN ('pending', 'approved')
                      AND COALESCE(b.handover_status, 'none') != 'returned'
                      AND (b.start_time < %s AND b.end_time > %s)
                    """,
                    (item_id, date_str, end_time, start_time),
                )
                occupied = int(cur.fetchone()[0] or 0)

            remaining = max(0, total - occupied)
            availability[str(item_id)] = {
                "total": total,
                "occupied": occupied,
                "remaining": remaining,
            }

        return jsonify({"availability": availability})
    finally:
        cur.close()
        conn.close()


# ==========================================
# 3. 管理員即時庫存與借出鑰匙看板
# ==========================================
@bookings_bp.route("/api/bookings/inventory", methods=["GET"])
def get_admin_inventory():
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = _get_current_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"error": "僅限管理員檢視庫存"}), 403

        # 統計各器材已領出（borrowed）與已核准待領（none）數量
        cur.execute("SELECT id, name, total_quantity FROM items ORDER BY id ASC")
        raw_items = cur.fetchall()

        items_out = []
        for item_id, name, total_qty in raw_items:
            if "鑰匙" in (name or ""):
                continue
            cur.execute(
                """
                SELECT COALESCE(SUM(bi.quantity), 0)
                FROM booking_items bi
                JOIN bookings b ON bi.booking_id = b.id
                WHERE bi.item_id = %s
                  AND LOWER(b.status) = 'approved'
                  AND COALESCE(b.handover_status, 'none') = 'borrowed'
                """,
                (item_id,),
            )
            borrowed_qty = int(cur.fetchone()[0] or 0)

            cur.execute(
                """
                SELECT COALESCE(SUM(bi.quantity), 0)
                FROM booking_items bi
                JOIN bookings b ON bi.booking_id = b.id
                WHERE bi.item_id = %s
                  AND LOWER(b.status) = 'approved'
                  AND COALESCE(b.handover_status, 'none') = 'none'
                """,
                (item_id,),
            )
            reserved_qty = int(cur.fetchone()[0] or 0)

            total = int(total_qty or 0)
            available = max(0, total - borrowed_qty)
            items_out.append({
                "id": item_id,
                "name": name,
                "total_quantity": total,
                "borrowed_quantity": borrowed_qty,
                "reserved_quantity": reserved_qty,
                "available_quantity": available,
            })

        # 統計教室鑰匙借出狀態
        cur.execute(
            """
            SELECT b.id, r.room_code, r.name, u.username, b.booking_date, b.start_time, b.end_time
            FROM bookings b
            JOIN rooms r ON b.room_id = r.id
            JOIN users u ON b.user_id = u.id
            WHERE b.room_id IS NOT NULL
              AND LOWER(b.status) = 'approved'
              AND COALESCE(b.handover_status, 'none') = 'borrowed'
            ORDER BY b.booking_date ASC, b.start_time ASC
            """
        )
        checked_out_keys = [
            {
                "booking_id": r[0],
                "room_label": _format_room_label(r[1], r[2]),
                "username": r[3],
                "booking_date": _fmt_date(r[4]),
                "time_range": f"{_fmt_time(r[5])}–{_fmt_time(r[6])}",
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            """
            SELECT COUNT(*)
            FROM bookings
            WHERE room_id IS NOT NULL
              AND LOWER(status) = 'approved'
              AND COALESCE(handover_status, 'none') = 'none'
            """
        )
        reserved_keys_count = int(cur.fetchone()[0] or 0)

        return jsonify({
            "items": items_out,
            "checked_out_keys": checked_out_keys,
            "reserved_keys_count": reserved_keys_count,
        })
    finally:
        cur.close()
        conn.close()


# ==========================================
# 4. 查詢借用紀錄列表（直接回傳陣列對接 bookings.html）
# ==========================================
@bookings_bp.route("/api/bookings", methods=["GET"])
def get_bookings():
    kw = (request.args.get("q") or "").strip().lower()

    conn = get_conn()
    cur = conn.cursor()
    try:
        user = _get_current_user(cur)
        if not user:
            return jsonify({"error": "請先登入帳號"}), 401

        query = """
            SELECT
                b.id, b.user_id, b.room_id, b.booking_date, b.start_time, b.end_time,
                b.purpose, b.status, b.admin_comment, b.handover_status,
                b.borrowed_at, b.returned_at,
                r.room_code, r.name AS room_name,
                u.username, u.email, u.phone
            FROM bookings b
            LEFT JOIN rooms r ON b.room_id = r.id
            JOIN users u ON b.user_id = u.id
            WHERE 1=1
        """
        params = []
        if not user["is_admin"]:
            query += " AND b.user_id = %s"
            params.append(user["id"])

        query += """
            ORDER BY
                CASE WHEN LOWER(b.status) = 'pending' THEN 0 ELSE 1 END ASC,
                b.booking_date DESC,
                b.start_time ASC,
                b.id DESC
        """
        cur.execute(query, params)

        result = []
        for r in cur.fetchall():
            bk_id = r[0]
            cur.execute(
                """
                SELECT i.id, i.name, bi.quantity
                FROM booking_items bi
                JOIN items i ON bi.item_id = i.id
                WHERE bi.booking_id = %s
                """,
                (bk_id,),
            )
            items = [{"item_id": i[0], "name": i[1], "quantity": i[2]} for i in cur.fetchall()]

            room_label = _format_room_label(r[12], r[13]) if r[2] else "僅借用器材（不佔用教室）"
            record = {
                "id": bk_id,
                "user_id": r[1],
                "room_id": r[2],
                "room_code": r[12] or "",
                "room_name": room_label,
                "booking_date": _fmt_date(r[3]),
                "start_time": _fmt_time(r[4]),
                "end_time": _fmt_time(r[5]),
                "purpose": r[6] or "",
                "status": (r[7] or "pending").lower(),
                "admin_comment": r[8] or "",
                "handover_status": (r[9] or "none").lower(),
                "borrowed_at": _fmt_ts(r[10]),
                "returned_at": _fmt_ts(r[11]),
                "username": r[14],
                "email": r[15],
                "phone": r[16] or "",
                "items": items,
            }

            if kw:
                haystack = f"#{bk_id} {record['room_code']} {record['room_name']} {record['booking_date']} {record['purpose']} {record['username']} {record['email']}".lower()
                if kw.lstrip("#") != str(bk_id) and kw not in haystack:
                    continue

            result.append(record)

        return jsonify(result)
    finally:
        cur.close()
        conn.close()


# ==========================================
# 5. 新增空間或器材借用申請（含防呆＋24 小時規範＋跨模組課程衝突檢查）
# ==========================================
@bookings_bp.route("/api/bookings", methods=["POST"])
def create_booking():
    data = request.get_json(silent=True) or {}
    raw_room_id = data.get("room_id")
    room_id = int(raw_room_id) if raw_room_id not in (None, "", 0, "0") else None
    booking_date = (data.get("booking_date") or "").strip()
    start_time = (data.get("start_time") or "").strip()[:5]
    end_time = (data.get("end_time") or "").strip()[:5]
    purpose = (data.get("purpose") or "").strip()
    items = data.get("items") or []

    if not booking_date or not start_time or not end_time or not purpose:
        return jsonify({"error": "請完整填寫借用日期、起訖時間與借用事由"}), 400

    has_valid_item = any(
        it.get("item_id") and int(it.get("quantity") or 0) > 0
        for it in items
    )
    if room_id is None and not has_valid_item:
        return jsonify({"error": "請至少選擇一間借用教室，或勾選一項借用器材（數量需大於 0）"}), 400

    if start_time >= end_time:
        return jsonify({"error": "結束時間必須晚於開始時間"}), 400

    try:
        start_dt = datetime.strptime(f"{booking_date} {start_time}", "%Y-%m-%d %H:%M")
    except ValueError:
        return jsonify({"error": "日期或時間格式錯誤"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        user = _get_current_user(cur)
        if not user:
            return jsonify({"error": "請先登入已通過審核的帳號"}), 401

        # 24 小時提前申請規範（非管理員）
        if not user["is_admin"] and (start_dt - datetime.now()).total_seconds() < 24 * 3600:
            return jsonify({"error": "線上借用須最遲於使用開始前 24 小時提出申請"}), 400

        # 若有借用空間，執行空間衝突與【跨模組排課衝突】雙重檢查
        if room_id is not None:
            cur.execute(
                """
                SELECT id, start_time, end_time
                FROM bookings
                WHERE room_id = %s
                  AND booking_date = %s
                  AND LOWER(status) IN ('pending', 'approved')
                  AND (start_time < %s AND end_time > %s)
                """,
                (room_id, booking_date, end_time, start_time),
            )
            bk_clash = cur.fetchone()
            if bk_clash:
                return jsonify({
                    "error": f"該教室於 {_fmt_time(bk_clash[1])}–{_fmt_time(bk_clash[2])} 已有借用申請，請選擇其他時段"
                }), 409

            cur.execute(
                """
                SELECT c.course_name, c.start_time, c.end_time, u.username
                FROM active_courses c
                JOIN users u ON c.teacher_id = u.id
                WHERE c.room_id = %s
                  AND c.course_date = %s
                  AND c.status = 'scheduled'
                  AND (c.start_time < %s AND c.end_time > %s)
                """,
                (room_id, booking_date, end_time, start_time),
            )
            course_clash = cur.fetchone()
            if course_clash:
                return jsonify({
                    "error": f"該教室於 {_fmt_time(course_clash[1])}–{_fmt_time(course_clash[2])} 已有正式排定課程「{course_clash[0]}」（{course_clash[3]} 老師），無法預約借用"
                }), 409

        # 檢查器材庫存上限（扣除同時段已佔用且未歸還數量）
        for it in items:
            item_id = it.get("item_id")
            qty = int(it.get("quantity") or 0)
            if not item_id or qty <= 0:
                continue
            cur.execute("SELECT name, total_quantity FROM items WHERE id = %s", (int(item_id),))
            item_row = cur.fetchone()
            if not item_row:
                return jsonify({"error": "所選借用器材不存在"}), 400

            # 查詢同一天、時間重疊，且狀態為審核中/已核准（尚未歸還）的已借出數量
            cur.execute(
                """
                SELECT COALESCE(SUM(bi.quantity), 0)
                FROM booking_items bi
                JOIN bookings b ON bi.booking_id = b.id
                WHERE bi.item_id = %s
                  AND b.booking_date = %s
                  AND LOWER(b.status) IN ('pending', 'approved')
                  AND COALESCE(b.handover_status, 'none') != 'returned'
                  AND (b.start_time < %s AND b.end_time > %s)
                """,
                (int(item_id), booking_date, end_time, start_time),
            )
            occupied_qty = int(cur.fetchone()[0] or 0)
            total_qty = int(item_row[1] or 0)
            remaining = max(0, total_qty - occupied_qty)

            if qty > remaining:
                return jsonify({
                    "error": f"「{item_row[0]}」該時段僅剩 {remaining} 件可借用（館藏總數 {total_qty}，已被預約 {occupied_qty}）"
                }), 409

        cur.execute(
            """
            INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, purpose, status, handover_status)
            VALUES (%s, %s, %s, %s, %s, %s, 'pending', 'none')
            RETURNING id
            """,
            (user["id"], room_id, booking_date, start_time, end_time, purpose),
        )
        booking_id = cur.fetchone()[0]

        for it in items:
            item_id = it.get("item_id")
            qty = int(it.get("quantity") or 0)
            if item_id and qty > 0:
                cur.execute(
                    "INSERT INTO booking_items (booking_id, item_id, quantity) VALUES (%s, %s, %s)",
                    (booking_id, int(item_id), qty),
                )

        conn.commit()
        return jsonify({"message": f"借用申請 #{booking_id} 已送出，請等待管理員審核", "id": booking_id}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"送出申請失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 6. 使用者取消申請 / 管理員審核 / 領還狀態更新
# ==========================================
@bookings_bp.route("/api/bookings/<int:booking_id>/cancel", methods=["PUT"])
def cancel_booking(booking_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = _get_current_user(cur)
        if not user:
            return jsonify({"error": "請先登入帳號"}), 401

        cur.execute("SELECT user_id, status FROM bookings WHERE id = %s", (booking_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "找不到該筆借用紀錄"}), 404
        if row[0] != user["id"] and not user["is_admin"]:
            return jsonify({"error": "只能取消自己的借用申請"}), 403
        if (row[1] or "").lower() != "pending":
            return jsonify({"error": "僅有待審核中的申請可以取消"}), 400

        cur.execute(
            "UPDATE bookings SET status = 'rejected', admin_comment = '申請人自行取消' WHERE id = %s",
            (booking_id,),
        )
        conn.commit()
        return jsonify({"message": "已取消該筆借用申請"})
    finally:
        cur.close()
        conn.close()


@bookings_bp.route("/api/bookings/<int:booking_id>/review", methods=["PUT"])
def review_booking(booking_id):
    data = request.get_json(silent=True) or {}
    status = (data.get("status") or "").strip().lower()
    admin_comment = (data.get("admin_comment") or "").strip()

    if status not in ("approved", "rejected"):
        return jsonify({"error": "審核狀態必須為 approved 或 rejected"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        user = _get_current_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"error": "僅限管理員執行審核"}), 403

        cur.execute(
            "SELECT room_id, booking_date, start_time, end_time FROM bookings WHERE id = %s",
            (booking_id,),
        )
        bk = cur.fetchone()
        if not bk:
            return jsonify({"error": "找不到該筆借用紀錄"}), 404

        if status == "approved":
            # 1. 若有借用教室，檢查空間與正式課程衝突
            if bk[0] is not None:
                cur.execute(
                    """
                    SELECT id FROM bookings
                    WHERE room_id = %s AND booking_date = %s AND id != %s
                      AND LOWER(status) = 'approved'
                      AND (start_time < %s AND end_time > %s)
                    """,
                    (bk[0], bk[1], booking_id, bk[3], bk[2]),
                )
                if cur.fetchone():
                    return jsonify({"error": "此時段已有其他已核准借用，無法重複核准"}), 409

                cur.execute(
                    """
                    SELECT course_name FROM active_courses
                    WHERE room_id = %s AND course_date = %s AND status = 'scheduled'
                      AND (start_time < %s AND end_time > %s)
                    """,
                    (bk[0], bk[1], bk[3], bk[2]),
                )
                c_clash = cur.fetchone()
                if c_clash:
                    return jsonify({"error": f"此時段與正式課程「{c_clash[0]}」衝突，無法核准"}), 409

            # 2. 二次檢查本申請單借用的器材是否超過該時段剩餘庫存
            cur.execute(
                """
                SELECT bi.item_id, bi.quantity, i.name, i.total_quantity
                FROM booking_items bi
                JOIN items i ON bi.item_id = i.id
                WHERE bi.booking_id = %s
                """,
                (booking_id,),
            )
            req_items = cur.fetchall()

            for item_id, req_qty, item_name, total_qty in req_items:
                cur.execute(
                    """
                    SELECT COALESCE(SUM(bi.quantity), 0)
                    FROM booking_items bi
                    JOIN bookings b ON bi.booking_id = b.id
                    WHERE bi.item_id = %s
                      AND b.booking_date = %s
                      AND b.id != %s
                      AND LOWER(b.status) = 'approved'
                      AND COALESCE(b.handover_status, 'none') != 'returned'
                      AND (b.start_time < %s AND b.end_time > %s)
                    """,
                    (item_id, bk[1], booking_id, bk[3], bk[2]),
                )
                approved_qty = int(cur.fetchone()[0] or 0)
                remaining = max(0, int(total_qty or 0) - approved_qty)

                if int(req_qty or 0) > remaining:
                    return jsonify({
                        "error": f"無法核准：「{item_name}」該時段僅剩 {remaining} 件可核准（館藏 {total_qty} 件，已核准 {approved_qty} 件）"
                    }), 409

        cur.execute(
            "UPDATE bookings SET status = %s, admin_comment = %s WHERE id = %s",
            (status, admin_comment, booking_id),
        )
        conn.commit()
        return jsonify({"message": "已核准通過該筆申請" if status == "approved" else "已退件該筆申請"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"審核失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


@bookings_bp.route("/api/bookings/<int:booking_id>/handover", methods=["PUT"])
def update_booking_handover(booking_id):
    data = request.get_json(silent=True) or {}
    handover_status = (data.get("handover_status") or "").strip().lower()

    if handover_status not in ("borrowed", "returned"):
        return jsonify({"error": "領還狀態必須為 borrowed 或 returned"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        user = _get_current_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"error": "僅限管理員登記領出與歸還"}), 403

        cur.execute("SELECT status FROM bookings WHERE id = %s", (booking_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "找不到該筆借用紀錄"}), 404
        if (row[0] or "").lower() != "approved":
            return jsonify({"error": "僅有已核准的借用單可進行領還登記"}), 400

        if handover_status == "borrowed":
            cur.execute(
                "UPDATE bookings SET handover_status = 'borrowed', borrowed_at = NOW() WHERE id = %s",
                (booking_id,),
            )
            msg = "已完成登記領出並記錄時間"
        else:
            cur.execute(
                "UPDATE bookings SET handover_status = 'returned', returned_at = NOW() WHERE id = %s",
                (booking_id,),
            )
            msg = "已完成登記歸還並釋放庫存"

        conn.commit()
        return jsonify({"message": msg})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"更新失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()
        # ==========================================
# 7. 管理員新增庫存品項
# ==========================================
@bookings_bp.route("/api/bookings/inventory", methods=["POST"])
def create_inventory_item():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    raw_qty = data.get("total_quantity")

    if not name:
        return jsonify({"error": "請輸入品項名稱"}), 400
    try:
        total_quantity = int(raw_qty)
        if total_quantity < 1:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"error": "館藏總數必須為大於 0 的整數"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        user = _get_current_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"error": "僅限管理員新增庫存品項"}), 403

        # 避免重複品項名稱
        cur.execute("SELECT id FROM items WHERE name = %s", (name,))
        if cur.fetchone():
            return jsonify({"error": f"品項「{name}」已存在，請勿重複新增"}), 409

        cur.execute(
            "INSERT INTO items (name, total_quantity) VALUES (%s, %s) RETURNING id",
            (name, total_quantity),
        )
        new_id = cur.fetchone()[0]
        if "鑰匙" not in name:
            cur.execute(
                """
                INSERT INTO room_items (room_id, item_id)
                SELECT id, %s FROM rooms WHERE is_bookable = TRUE
                """,
                (new_id,),
            )
        conn.commit()
        return jsonify({"message": f"已新增庫存品項「{name}」（館藏 {total_quantity}）", "id": new_id}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"新增失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()
        # ==========================================
# 8. 管理員刪除庫存品項
# ==========================================
@bookings_bp.route("/api/bookings/inventory/<int:item_id>", methods=["DELETE"])
def delete_inventory_item(item_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = _get_current_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"error": "僅限管理員刪除庫存品項"}), 403

        cur.execute("SELECT name FROM items WHERE id = %s", (item_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "找不到該庫存品項"}), 404

        item_name = row[0] or ""
        if "鑰匙" in item_name:
            return jsonify({"error": "系統預設的「教室鑰匙」不可刪除"}), 400

        # 檢查是否已有借用紀錄（避免破壞外鍵關聯或歷史資料）
        cur.execute("SELECT COUNT(*) FROM booking_items WHERE item_id = %s", (item_id,))
        used_count = int(cur.fetchone()[0] or 0)
        if used_count > 0:
            return jsonify({
                "error": f"「{item_name}」已有 {used_count} 筆借用紀錄，為保留歷史資料無法刪除"
            }), 409

        # 先刪除 room_items 關聯，再刪除 items 本身
        cur.execute("DELETE FROM room_items WHERE item_id = %s", (item_id,))
        cur.execute("DELETE FROM items WHERE id = %s", (item_id,))
        conn.commit()
        return jsonify({"message": f"已刪除庫存品項「{item_name}」"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"刪除失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()