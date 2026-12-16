from datetime import datetime, timedelta
from flask import Blueprint, request, jsonify
from db import get_conn

bookings_bp = Blueprint("bookings", __name__)

BOOKING_LEAD_HOURS = 24  # 一般師生借用最後期限：至少須於使用開始前 24 小時提出申請


def ensure_handover_timestamp_columns(cur):
    """自動確保 bookings 資料表具備領出時間 (borrowed_at) 與歸還時間 (returned_at) 欄位"""
    cur.execute(
        """
        ALTER TABLE bookings
        ADD COLUMN IF NOT EXISTS borrowed_at TIMESTAMP NULL,
        ADD COLUMN IF NOT EXISTS returned_at TIMESTAMP NULL
        """
    )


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
    }


def format_room_label(room_code, room_name):
    """防重複組合教室代碼與名稱"""
    if not room_code:
        return "純物品借用（不佔用教室）"
    if not room_name or room_code == room_name:
        return room_code
    return f"{room_code} · {room_name}"


def is_key_item(item_name):
    """判斷物品是否為教室鑰匙（須隨教室借用，且每間教室僅限 1 把）"""
    return "鑰匙" in (item_name or "")


# ==========================================
# 1. 取得可借用教室與可借用物品清單
# ==========================================
@bookings_bp.route("/api/bookings/resources", methods=["GET"])
def get_booking_resources():
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, room_code, name, department, floor, capacity, equipment
            FROM rooms
            WHERE is_bookable = TRUE
            ORDER BY
                CASE floor
                    WHEN '4F' THEN 1
                    WHEN '3F' THEN 2
                    WHEN '2F' THEN 3
                    WHEN '1F' THEN 4
                    WHEN 'B1' THEN 5
                    WHEN '教A' THEN 6
                    ELSE 9
                END,
                room_code ASC
            """
        )
        rooms = []
        for r in cur.fetchall():
            rooms.append({
                "id": r[0],
                "room_code": r[1],
                "name": r[2],
                "display_name": format_room_label(r[1], r[2]),
                "department": r[3] or "管理學院",
                "floor": r[4] or "",
                "capacity": r[5] or 0,
                "equipment": r[6] or "",
            })

        cur.execute("SELECT id, name, total_quantity FROM items ORDER BY id ASC")
        items = []
        for i in cur.fetchall():
            effective_qty = 1 if is_key_item(i[1]) else i[2]
            items.append({
                "id": i[0],
                "name": i[1],
                "total_quantity": effective_qty,
                "is_key": is_key_item(i[1]),
            })

        cur.execute("SELECT room_id, item_id FROM room_items")
        room_item_map = {}
        for rid, iid in cur.fetchall():
            room_item_map.setdefault(str(rid), []).append(iid)

        return jsonify({
            "rooms": rooms,
            "items": items,
            "room_item_map": room_item_map,
            "lead_hours": BOOKING_LEAD_HOURS,
        })
    finally:
        cur.close()
        conn.close()


# ==========================================
<<<<<<< Updated upstream
# 1-1. 管理員專屬：查詢借用物品即時庫存與教室鑰匙領出／待領狀態
=======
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
            FROM courses c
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
>>>>>>> Stashed changes
# ==========================================
@bookings_bp.route("/api/bookings/inventory", methods=["GET"])
def get_inventory_summary():
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"error": "僅限管理員檢視物品庫存總覽"}), 403

        cur.execute(
            """
            SELECT
                i.id,
                i.name,
                i.total_quantity,
                COALESCE(SUM(CASE WHEN b.status = 'approved' AND b.handover_status = 'borrowed' THEN bi.quantity ELSE 0 END), 0) AS borrowed_qty,
                COALESCE(SUM(CASE WHEN b.status = 'approved' AND COALESCE(b.handover_status, 'none') = 'none' THEN bi.quantity ELSE 0 END), 0) AS reserved_qty
            FROM items i
            LEFT JOIN booking_items bi ON i.id = bi.item_id
            LEFT JOIN bookings b ON bi.booking_id = b.id
            GROUP BY i.id, i.name, i.total_quantity
            ORDER BY i.id ASC
            """
        )
        items_inventory = []
        for row in cur.fetchall():
            if is_key_item(row[1]):
                continue
            total_qty = int(row[2] or 0)
            borrowed_qty = int(row[3] or 0)
            reserved_qty = int(row[4] or 0)
            available_now = max(0, total_qty - borrowed_qty)
            items_inventory.append({
                "id": row[0],
                "name": row[1],
                "total_quantity": total_qty,
                "borrowed_quantity": borrowed_qty,
                "reserved_quantity": reserved_qty,
                "available_quantity": available_now,
            })

        cur.execute(
            """
            SELECT b.id, r.room_code, r.name, u.username, b.booking_date, b.start_time, b.end_time
            FROM bookings b
            JOIN rooms r ON b.room_id = r.id
            JOIN users u ON b.user_id = u.id
            WHERE b.room_id IS NOT NULL
              AND b.status = 'approved'
              AND b.handover_status = 'borrowed'
            ORDER BY r.room_code ASC, b.booking_date ASC
            """
        )
        checked_out_keys = [
            {
                "booking_id": r[0],
                "room_label": format_room_label(r[1], r[2]),
                "username": r[3],
                "booking_date": r[4].strftime("%Y-%m-%d"),
                "time_range": f"{r[5].strftime('%H:%M')}–{r[6].strftime('%H:%M')}",
            }
            for r in cur.fetchall()
        ]

        cur.execute(
            """
            SELECT COUNT(*)
            FROM bookings b
            WHERE b.room_id IS NOT NULL
              AND b.status = 'approved'
              AND COALESCE(b.handover_status, 'none') = 'none'
            """
        )
        reserved_keys_count = int(cur.fetchone()[0] or 0)

        return jsonify({
            "items": items_inventory,
            "checked_out_keys": checked_out_keys,
            "reserved_keys_count": reserved_keys_count,
        })
    finally:
        cur.close()
        conn.close()


# ==========================================
# 2. 查詢單日/指定教室已佔用時段（包含核准/待審借用 + 已排定課程）
# ==========================================
@bookings_bp.route("/api/bookings/availability", methods=["GET"])
def check_availability():
    booking_date = (request.args.get("date") or "").strip()
    room_id = request.args.get("room_id")

    if not booking_date:
        return jsonify({"error": "請提供查詢日期"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        occupied = []

        if room_id and str(room_id).isdigit():
            cur.execute(
                """
                SELECT b.start_time, b.end_time, b.status, b.purpose, u.username
                FROM bookings b
                JOIN users u ON b.user_id = u.id
                WHERE b.booking_date = %s
                  AND b.room_id = %s
                  AND b.status IN ('pending', 'approved')
                  AND COALESCE(b.handover_status, 'none') != 'returned'
                ORDER BY b.start_time ASC
                """,
                (booking_date, int(room_id)),
            )
            for row in cur.fetchall():
                occupied.append({
                    "type": "booking",
                    "start_time": row[0].strftime("%H:%M"),
                    "end_time": row[1].strftime("%H:%M"),
                    "status": row[2],
                    "title": f"空間／鑰匙已預約（{'已核准' if row[2] == 'approved' else '審核中'}）",
                    "owner": row[4],
                })

            cur.execute(
                """
                SELECT c.start_time, c.end_time, c.course_name, u.username
                FROM courses c
                JOIN users u ON c.teacher_id = u.id
                WHERE c.course_date = %s AND c.room_id = %s AND c.status = 'scheduled'
                ORDER BY c.start_time ASC
                """,
                (booking_date, int(room_id)),
            )
            for row in cur.fetchall():
                occupied.append({
                    "type": "course",
                    "start_time": row[0].strftime("%H:%M"),
                    "end_time": row[1].strftime("%H:%M"),
                    "status": "scheduled",
                    "title": f"課程排課：{row[2]}",
                    "owner": row[3],
                })

        cur.execute("SELECT id, name, total_quantity FROM items ORDER BY id ASC")
        items_stock = [
            {
                "id": r[0],
                "name": r[1],
                "total_quantity": 1 if is_key_item(r[1]) else r[2],
            }
            for r in cur.fetchall()
        ]

        return jsonify({
            "date": booking_date,
            "room_id": int(room_id) if (room_id and str(room_id).isdigit()) else None,
            "occupied": occupied,
            "items": items_stock,
        })
    finally:
        cur.close()
        conn.close()


# ==========================================
# 3. 送出借用申請（每間教室僅限借用 1 把鑰匙；純器材借用禁止單借鑰匙）
# ==========================================
@bookings_bp.route("/api/bookings", methods=["POST"])
def create_booking():
    data = request.get_json(silent=True) or {}
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user:
            return jsonify({"error": "請先登入已通過審核的帳號後再進行借用操作"}), 401

        raw_room_id = data.get("room_id")
        room_id = int(raw_room_id) if (raw_room_id not in (None, "", 0, "0")) else None
        booking_date_str = (data.get("booking_date") or "").strip()
        start_time_str = (data.get("start_time") or "").strip()
        end_time_str = (data.get("end_time") or "").strip()
        purpose = (data.get("purpose") or "").strip()
        req_items = data.get("items") or []

        if not booking_date_str or not start_time_str or not end_time_str:
            return jsonify({"error": "借用日期、開始時間與結束時間為必填欄位"}), 400

        if not purpose:
            return jsonify({"error": "請填寫借用事由（例如：專題討論、社團活動、課程使用）"}), 400

        if room_id is None and len(req_items) == 0:
            return jsonify({"error": "請至少選擇一間借用教室或一項借用物品"}), 400

        try:
            start_dt = datetime.strptime(f"{booking_date_str} {start_time_str[:5]}", "%Y-%m-%d %H:%M")
            end_dt = datetime.strptime(f"{booking_date_str} {end_time_str[:5]}", "%Y-%m-%d %H:%M")
        except ValueError:
            return jsonify({"error": "日期或時間格式不正確"}), 400

        if end_dt <= start_dt:
            return jsonify({"error": "結束時間必須晚於開始時間"}), 400

        now = datetime.now()
        if not user["is_admin"]:
            deadline_limit = now + timedelta(hours=BOOKING_LEAD_HOURS)
            if start_dt < deadline_limit:
                return jsonify({
                    "error": f"已超過線上借用最後期限！一般申請最遲須於使用開始前 {BOOKING_LEAD_HOURS} 小時提出（最早可預約時段為 {deadline_limit.strftime('%Y-%m-%d %H:%M')} 之後）。如有緊急需求請洽管理學院辦公室。"
                }), 400

        if room_id is not None:
            cur.execute("SELECT room_code, name, is_bookable FROM rooms WHERE id = %s", (room_id,))
            room_row = cur.fetchone()
            if not room_row:
                return jsonify({"error": "找不到指定的教室"}), 404
            if not room_row[2]:
                return jsonify({"error": f"「{room_row[0]} {room_row[1]}」為行政或研究專用空間，不開放線上借用"}), 400

            cur.execute(
                """
                SELECT id FROM bookings
                WHERE room_id = %s
                  AND booking_date = %s
                  AND status IN ('pending', 'approved')
                  AND COALESCE(handover_status, 'none') != 'returned'
                  AND start_time < %s
                  AND end_time > %s
                """,
                (room_id, booking_date_str, end_time_str, start_time_str),
            )
            if cur.fetchone():
                return jsonify({
                    "error": "每間教室僅能借用一把鑰匙，該教室在此時段已有其他借用申請或已核准預約，請更換時段或教室"
                }), 409

            cur.execute(
                """
                SELECT course_name FROM courses
                WHERE room_id = %s
                  AND course_date = %s
                  AND status = 'scheduled'
                  AND start_time < %s
                  AND end_time > %s
                """,
                (room_id, booking_date_str, end_time_str, start_time_str),
            )
            conflict_course = cur.fetchone()
            if conflict_course:
                return jsonify({"error": f"該時段已有正式排課「{conflict_course[0]}」，無法預約借用"}), 409

        validated_items = []
        seen_item_ids = set()
        for entry in req_items:
            iid = int(entry.get("item_id", 0))
            qty = int(entry.get("quantity", 0))
            if iid <= 0 or qty <= 0:
                continue
            if iid in seen_item_ids:
                return jsonify({"error": "同一品項請勿重複送出"}), 400
            seen_item_ids.add(iid)

            cur.execute("SELECT name, total_quantity FROM items WHERE id = %s", (iid,))
            item_row = cur.fetchone()
            if not item_row:
                return jsonify({"error": f"找不到指定的物品（ID: {iid}）"}), 404

            item_name, raw_total_qty = item_row[0], item_row[1]

            if is_key_item(item_name):
                if room_id is None:
                    return jsonify({"error": f"「{item_name}」須隨同教室空間借用申請，無法於純器材借用單獨借用"}), 400
                if qty > 1:
                    return jsonify({"error": "每間教室僅限借用 1 把鑰匙"}), 400
                validated_items.append((iid, 1))
                continue

            cur.execute(
                """
                SELECT COALESCE(SUM(bi.quantity), 0)
                FROM booking_items bi
                JOIN bookings b ON bi.booking_id = b.id
                WHERE bi.item_id = %s
                  AND b.booking_date = %s
                  AND b.status IN ('pending', 'approved')
                  AND COALESCE(b.handover_status, 'none') != 'returned'
                  AND b.start_time < %s
                  AND b.end_time > %s
                """,
                (iid, booking_date_str, end_time_str, start_time_str),
            )

            used_qty = cur.fetchone()[0] or 0
            available_qty = raw_total_qty - used_qty
            if qty > available_qty:
                return jsonify({
                    "error": f"「{item_name}」在該時段剩餘數量不足（剩餘 {max(0, available_qty)} 件，您申請了 {qty} 件）"
                }), 409

            validated_items.append((iid, qty))

        initial_status = "approved" if user["is_admin"] else "pending"
        admin_note = "管理員後台直接登記核准" if user["is_admin"] else None

        cur.execute(
            """
            INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, purpose, status, admin_comment)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (user["id"], room_id, booking_date_str, start_time_str, end_time_str, purpose, initial_status, admin_note),
        )
        booking_id = cur.fetchone()[0]

        for iid, qty in validated_items:
            cur.execute(
                "INSERT INTO booking_items (booking_id, item_id, quantity) VALUES (%s, %s, %s)",
                (booking_id, iid, qty),
            )

        conn.commit()
        msg = (
            f"管理員場地／器材登記已完成並自動核准！（借用編號 #{booking_id}）"
            if user["is_admin"]
            else f"借用申請已送出（借用編號 #{booking_id}）！請靜待管理員審核，可於紀錄頁輸入編號查詢進度。"
        )
        return jsonify({"message": msg, "booking_id": booking_id, "status": initial_status}), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"借用申請失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


def _hydrate_booking_rows(cur, rows):
    """將 bookings 查詢結果組裝成含隨借物品清單與領還時間戳記的字典陣列"""
    booking_ids = [r[0] for r in rows]
    items_by_booking = {}
    if booking_ids:
        cur.execute(
            """
            SELECT bi.booking_id, i.id, i.name, bi.quantity
            FROM booking_items bi
            JOIN items i ON bi.item_id = i.id
            WHERE bi.booking_id = ANY(%s)
            ORDER BY i.id ASC
            """,
            (booking_ids,),
        )
        for bid, iid, iname, qty in cur.fetchall():
            items_by_booking.setdefault(bid, []).append({
                "item_id": iid,
                "name": iname,
                "quantity": qty,
            })

    results = []
    for r in rows:
        results.append({
            "id": r[0],
            "user_id": r[1],
            "username": r[2],
            "email": r[3],
            "phone": r[4] or "",
            "room_id": r[5],
            "room_code": r[6] or "",
            "room_name": format_room_label(r[6], r[7]),
            "booking_date": r[8].strftime("%Y-%m-%d"),
            "start_time": r[9].strftime("%H:%M"),
            "end_time": r[10].strftime("%H:%M"),
            "purpose": r[11] or "",
            "status": r[12],
            "admin_comment": r[13] or "",
            "handover_status": r[14] or "none",
            "created_at": r[15].strftime("%Y-%m-%d %H:%M") if r[15] else "",
            "borrowed_at": r[16].strftime("%Y-%m-%d %H:%M") if r[16] else "",
            "returned_at": r[17].strftime("%Y-%m-%d %H:%M") if r[17] else "",
            "items": items_by_booking.get(r[0], []),
        })
    return results


# ==========================================
# 4. 查詢借用紀錄（支援關鍵字 / 單號搜尋；管理員看全院，師生看個人）
# ==========================================
@bookings_bp.route("/api/bookings", methods=["GET"])
def list_bookings():
    conn = get_conn()
    cur = conn.cursor()
    try:
        ensure_handover_timestamp_columns(cur)
        conn.commit()

        user = get_verified_user(cur)
        if not user:
            return jsonify({"error": "請先登入已通過審核的帳號"}), 401

        scope = request.args.get("scope", "auto")
        keyword = (request.args.get("q") or "").strip()
        clean_id_str = keyword.lstrip("#").strip()

        conditions = []
        params = []

        if not (user["is_admin"] and scope != "mine"):
            conditions.append("b.user_id = %s")
            params.append(user["id"])

        if keyword:
            like_pat = f"%{keyword}%"
            if clean_id_str.isdigit():
                conditions.append(
                    """(
                        b.id = %s
                        OR CAST(b.id AS TEXT) LIKE %s
                        OR COALESCE(r.room_code, '') ILIKE %s
                        OR COALESCE(r.name, '') ILIKE %s
                        OR COALESCE(b.purpose, '') ILIKE %s
                        OR COALESCE(u.username, '') ILIKE %s
                        OR COALESCE(u.email, '') ILIKE %s
                    )"""
                )
                params.extend([int(clean_id_str), f"%{clean_id_str}%", like_pat, like_pat, like_pat, like_pat, like_pat])
            else:
                conditions.append(
                    """(
                        COALESCE(r.room_code, '') ILIKE %s
                        OR COALESCE(r.name, '') ILIKE %s
                        OR COALESCE(b.purpose, '') ILIKE %s
                        OR COALESCE(u.username, '') ILIKE %s
                        OR COALESCE(u.email, '') ILIKE %s
                        OR CAST(b.booking_date AS TEXT) LIKE %s
                    )"""
                )
                params.extend([like_pat, like_pat, like_pat, like_pat, like_pat, like_pat])

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        if user["is_admin"] and scope != "mine":
            order_clause = """
                ORDER BY
                    CASE b.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                    b.booking_date DESC,
                    b.start_time ASC
            """
        else:
            order_clause = "ORDER BY b.booking_date DESC, b.start_time ASC"

        cur.execute(
            f"""
            SELECT b.id, b.user_id, u.username, u.email, u.phone,
                   b.room_id, r.room_code, r.name,
                   b.booking_date, b.start_time, b.end_time,
                   b.purpose, b.status, b.admin_comment, b.handover_status,
                   b.created_at, b.borrowed_at, b.returned_at
            FROM bookings b
            JOIN users u ON b.user_id = u.id
            LEFT JOIN rooms r ON b.room_id = r.id
            {where_clause}
            {order_clause}
            """,
            tuple(params),
        )

        rows = cur.fetchall()
        return jsonify(_hydrate_booking_rows(cur, rows))
    finally:
        cur.close()
        conn.close()


# ==========================================
# 4-1. 查詢單筆借用紀錄
# ==========================================
@bookings_bp.route("/api/bookings/<int:booking_id>", methods=["GET"])
def get_single_booking(booking_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        ensure_handover_timestamp_columns(cur)
        conn.commit()

        user = get_verified_user(cur)
        if not user:
            return jsonify({"error": "請先登入已通過審核的帳號"}), 401

        cur.execute(
            """
            SELECT b.id, b.user_id, u.username, u.email, u.phone,
                   b.room_id, r.room_code, r.name,
                   b.booking_date, b.start_time, b.end_time,
                   b.purpose, b.status, b.admin_comment, b.handover_status,
                   b.created_at, b.borrowed_at, b.returned_at
            FROM bookings b
            JOIN users u ON b.user_id = u.id
            LEFT JOIN rooms r ON b.room_id = r.id
            WHERE b.id = %s
            """,
            (booking_id,),
        )
        row = cur.fetchone()
        if not row:
            return jsonify({"error": f"找不到編號 #{booking_id} 的借用紀錄"}), 404

        if not user["is_admin"] and row[1] != user["id"]:
            return jsonify({"error": "您僅能查詢自己的借用紀錄"}), 403

        return jsonify(_hydrate_booking_rows(cur, [row])[0])
    finally:
        cur.close()
        conn.close()


# ==========================================
# 5. 申請人自行取消尚在審核中的借用申請
# ==========================================
@bookings_bp.route("/api/bookings/<int:booking_id>/cancel", methods=["PUT"])
def cancel_booking(booking_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user:
            return jsonify({"error": "請先登入"}), 401

        cur.execute("SELECT user_id, status FROM bookings WHERE id = %s", (booking_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "找不到該筆借用紀錄"}), 404

        if row[0] != user["id"] and not user["is_admin"]:
            return jsonify({"error": "無權限取消他人的借用申請"}), 403

        if row[1] != "pending" and not user["is_admin"]:
            return jsonify({"error": "僅限「待審核」狀態的申請可由申請人自行取消，已核准紀錄請洽管理員"}), 400

        cur.execute(
            "UPDATE bookings SET status = 'rejected', admin_comment = COALESCE(admin_comment, '申請人自行取消') WHERE id = %s",
            (booking_id,),
        )
        conn.commit()
        return jsonify({"message": f"已取消借用申請 #{booking_id}"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"取消失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 6. 管理員專屬：審核通過 / 退件
# ==========================================
@bookings_bp.route("/api/bookings/<int:booking_id>/review", methods=["PUT"])
def review_booking(booking_id):
    data = request.get_json(silent=True) or {}
    decision = (data.get("status") or "").strip()
    comment = (data.get("admin_comment") or "").strip()

    if decision not in ("approved", "rejected"):
        return jsonify({"error": "審核狀態僅限 approved 或 rejected"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        user = get_verified_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"error": "僅限管理員執行借用審核"}), 403

        cur.execute(
            "SELECT room_id, booking_date, start_time, end_time FROM bookings WHERE id = %s",
            (booking_id,),
        )
        bk = cur.fetchone()
        if not bk:
            return jsonify({"error": "找不到該筆借用申請"}), 404

        if decision == "approved" and bk[0] is not None:
            cur.execute(
                """
                SELECT id FROM bookings
                WHERE room_id = %s
                  AND booking_date = %s
                  AND status = 'approved'
                  AND COALESCE(handover_status, 'none') != 'returned'
                  AND id != %s
                  AND start_time < %s
                  AND end_time > %s
                """,
                (bk[0], bk[1], booking_id, bk[3], bk[2]),
            )
            if cur.fetchone():
                return jsonify({"error": "每間教室僅能借用一把鑰匙，此時段已有其他「已核准」借用紀錄，無法重複核准"}), 409

        cur.execute(
            "UPDATE bookings SET status = %s, admin_comment = %s WHERE id = %s",
            (decision, comment or None, booking_id),
        )
        conn.commit()
        label = "已核准通過" if decision == "approved" else "已退件"
        return jsonify({"message": f"借用申請 #{booking_id} {label}"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"審核失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 7. 管理員專屬：物品／鑰匙領用 / 歸還登記（記錄確切時間戳記以留存軌跡）
# ==========================================
@bookings_bp.route("/api/bookings/<int:booking_id>/handover", methods=["PUT"])
def update_handover_status(booking_id):
    data = request.get_json(silent=True) or {}
    handover = (data.get("handover_status") or "").strip()
    if handover not in ("borrowed", "returned"):
        return jsonify({"error": "無效的領用狀態，僅支援領出（borrowed）或歸還（returned）"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        ensure_handover_timestamp_columns(cur)

        user = get_verified_user(cur)
        if not user or not user["is_admin"]:
            return jsonify({"error": "僅限管理員操作物品領用與歸還登記"}), 403

        cur.execute("SELECT status, room_id, COALESCE(handover_status, 'none') FROM bookings WHERE id = %s", (booking_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "找不到該筆借用紀錄"}), 404
        if row[0] != "approved":
            return jsonify({"error": "僅限「已核准」的申請才能辦理領用或歸還"}), 400

        current_handover = row[2]
        action_time = datetime.now()
        action_time_str = action_time.strftime("%Y-%m-%d %H:%M")

        if handover == "borrowed":
            if current_handover == "borrowed":
                return jsonify({"error": f"借用單 #{booking_id} 已經處於「已領出」狀態，請勿重複登記"}), 400
            if current_handover == "returned":
                return jsonify({"error": f"借用單 #{booking_id} 已經歸還結案，無法再次登記領出"}), 400

            if row[1] is not None:
                cur.execute(
                    """
                    SELECT id FROM bookings
                    WHERE room_id = %s
                      AND status = 'approved'
                      AND handover_status = 'borrowed'
                      AND id != %s
                    """,
                    (row[1], booking_id),
                )
                other = cur.fetchone()
                if other:
                    return jsonify({
                        "error": f"無法登記領出：該教室鑰匙目前尚在借用單 #{other[0]} 名下未歸還（每間教室僅有一把鑰匙）。"
                    }), 409

            cur.execute(
                "UPDATE bookings SET handover_status = 'borrowed', borrowed_at = %s WHERE id = %s",
                (action_time, booking_id),
            )
            conn.commit()
            return jsonify({
                "message": f"借用單 #{booking_id} 已確認登記領出（領出時間：{action_time_str}）",
                "borrowed_at": action_time_str,
            })

        elif handover == "returned":
            if current_handover != "borrowed":
                return jsonify({"error": "必須先完成「登記領出」，才能辦理「登記歸還」"}), 400

            cur.execute(
                "UPDATE bookings SET handover_status = 'returned', returned_at = %s WHERE id = %s",
                (action_time, booking_id),
            )
            conn.commit()
            return jsonify({
                "message": f"借用單 #{booking_id} 已確認登記歸還結案（歸還時間：{action_time_str}）",
                "returned_at": action_time_str,
            })
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"狀態更新失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()