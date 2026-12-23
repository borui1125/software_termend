import os
import uuid
import psycopg2
from flask import Blueprint, jsonify, request
from werkzeug.utils import secure_filename
from db import get_conn

spaces_bp = Blueprint("spaces", __name__)


def _require_admin(cur):
    raw_id = request.headers.get("X-User-Id")
    if not raw_id or not str(raw_id).isdigit():
        return None, (jsonify({"error": "請先登入帳號"}), 401)

    cur.execute(
        """
        SELECT u.id, u.username, r.name, u.status
        FROM users u
        LEFT JOIN roles r ON u.role_id = r.id
        WHERE u.id = %s
        """,
        (int(raw_id),),
    )
    row = cur.fetchone()
    if not row or row[3] != "approved" or (row[2] != "Admin" and row[0] != 1):
        # 雙重確認角色名稱或 role_id
        cur.execute("SELECT role_id, status FROM users WHERE id = %s", (int(raw_id),))
        u_chk = cur.fetchone()
        if not u_chk or u_chk[1] != "approved" or u_chk[0] != 1:
            return None, (jsonify({"error": "僅限管理員操作教室資料"}), 403)
    return {"id": row[0], "username": row[1]}, None


@spaces_bp.route("/api/spaces", methods=["GET"])
def get_spaces():
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, room_code, name, department, floor, capacity, equipment,
                   description, panorama_url, is_bookable, map_x, map_y, image_url
            FROM rooms
            ORDER BY floor ASC, room_code ASC
            """
        )
        rooms = [
            {
                "id": r[0],
                "room_code": r[1],
                "name": r[2],
                "department": r[3] or "管理學院",
                "floor": r[4] or "",
                "capacity": r[5],
                "equipment": r[6] or "",
                "description": r[7] or "",
                "panorama_url": r[8] or "",
                "is_bookable": r[9],
                "map_x": float(r[10]) if r[10] is not None else None,
                "map_y": float(r[11]) if r[11] is not None else None,
                "image_url": r[12] or "",
            }
            for r in cur.fetchall()
        ]
        return jsonify({"rooms": rooms})
    finally:
        cur.close()
        conn.close()


@spaces_bp.route("/api/spaces/rooms", methods=["POST"])
def create_room():
    data = request.get_json(silent=True) or {}
    room_code = (data.get("room_code") or "").strip()
    name = (data.get("name") or "").strip()
    floor = (data.get("floor") or "").strip()
    equipment = (data.get("equipment") or "").strip()
    description = (data.get("description") or "").strip()
    panorama_url = (data.get("panorama_url") or "").strip()
    image_url = (data.get("image_url") or "").strip()
    raw_x = data.get("map_x")
    raw_y = data.get("map_y")
    map_x = float(raw_x) if raw_x not in (None, "") else None
    map_y = float(raw_y) if raw_y not in (None, "") else None

    raw_cap = data.get("capacity")
    capacity = int(raw_cap) if raw_cap not in (None, "") else None

    if not room_code or not name or not floor:
        return jsonify({"error": "教室代碼、教室名稱與所在樓層為必填欄位"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        _, err = _require_admin(cur)
        if err:
            return err

        cur.execute(
            """
            INSERT INTO rooms (room_code, name, floor, capacity, equipment, description, panorama_url, image_url, map_x, map_y, is_bookable)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
            RETURNING id
            """,
            (room_code, name, floor, capacity, equipment, description, panorama_url or None, image_url or None, map_x, map_y),
        )
        new_id = cur.fetchone()[0]
        conn.commit()
        return jsonify({"message": "教室已成功新增", "id": new_id}), 201
    except psycopg2.IntegrityError:
        conn.rollback()
        return jsonify({"error": f"教室代碼「{room_code}」已存在，請勿重複建立"}), 409
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"新增失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


@spaces_bp.route("/api/spaces/rooms/<int:room_id>", methods=["PUT"])
def update_room(room_id):
    data = request.get_json(silent=True) or {}
    room_code = (data.get("room_code") or "").strip()
    name = (data.get("name") or "").strip()
    floor = (data.get("floor") or "").strip()
    equipment = (data.get("equipment") or "").strip()
    description = (data.get("description") or "").strip()
    panorama_url = (data.get("panorama_url") or "").strip()
    image_url = (data.get("image_url") or "").strip()
    raw_x = data.get("map_x")
    raw_y = data.get("map_y")
    map_x = float(raw_x) if raw_x not in (None, "") else None
    map_y = float(raw_y) if raw_y not in (None, "") else None

    raw_cap = data.get("capacity")
    capacity = int(raw_cap) if raw_cap not in (None, "") else None

    if not room_code or not name or not floor:
        return jsonify({"error": "教室代碼、教室名稱與所在樓層為必填欄位"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        _, err = _require_admin(cur)
        if err:
            return err

        cur.execute("SELECT id FROM rooms WHERE id = %s", (room_id,))
        if not cur.fetchone():
            return jsonify({"error": "找不到指定教室"}), 404

        cur.execute(
            """
            UPDATE rooms
            SET room_code = %s, name = %s, floor = %s, capacity = %s,
                equipment = %s, description = %s, panorama_url = %s, image_url = %s, map_x = %s, map_y = %s
            WHERE id = %s
            """,
            (room_code, name, floor, capacity, equipment, description, panorama_url or None, image_url or None, map_x, map_y, room_id),
        )
        conn.commit()
        return jsonify({"message": "教室資料已更新"})
    except psycopg2.IntegrityError:
        conn.rollback()
        return jsonify({"error": f"教室代碼「{room_code}」與其他教室重複"}), 409
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"更新失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


@spaces_bp.route("/api/spaces/rooms/<int:room_id>", methods=["DELETE"])
def delete_room(room_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        _, err = _require_admin(cur)
        if err:
            return err

        cur.execute("SELECT room_code FROM rooms WHERE id = %s", (room_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "找不到指定教室"}), 404

        cur.execute(
            "SELECT id FROM bookings WHERE room_id = %s AND LOWER(status) IN ('pending', 'approved', 'checked_out', 'checkedout')",
            (room_id,),
        )
        if cur.fetchone():
            return jsonify({"error": "此教室仍有進行中或待審核的借用單，無法刪除"}), 409

        cur.execute("SELECT id FROM courses WHERE room_id = %s", (room_id,))
        if cur.fetchone():
            return jsonify({"error": "此教室尚有排課紀錄，請先調整課程教室後再刪除"}), 409

        cur.execute("DELETE FROM rooms WHERE id = %s", (room_id,))
        conn.commit()
        return jsonify({"message": f"教室「{row[0]}」已刪除"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"刪除失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()
    # ==========================================
# 上傳教室照片（存至專案的 image/rooms/）
# ==========================================
ALLOWED_IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "gif"}
# 假設 spaces.py 在 backend/ 裡面，先退回上一層 (..)，再進入 frontend/image/rooms
UPLOAD_ROOMS_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "image", "rooms")
)


@spaces_bp.route("/api/spaces/upload-image", methods=["POST"])
def upload_room_image():
    conn = get_conn()
    cur = conn.cursor()
    try:
        _, err = _require_admin(cur)
        if err:
            return err
    finally:
        cur.close()
        conn.close()

    if "file" not in request.files:
        return jsonify({"error": "沒有收到圖片檔案"}), 400

    f = request.files["file"]
    if not f or not f.filename:
        return jsonify({"error": "請選擇一張圖片"}), 400

    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in ALLOWED_IMAGE_EXTS:
        return jsonify({"error": "僅支援 png、jpg、jpeg、webp、gif 格式"}), 400

    os.makedirs(UPLOAD_ROOMS_DIR, exist_ok=True)
    filename = secure_filename(f"room_{uuid.uuid4().hex[:12]}.{ext}")
    save_path = os.path.join(UPLOAD_ROOMS_DIR, filename)
    f.save(save_path)

    return jsonify({
        "message": "照片上傳成功",
        # 因為 rooms.html 在 frontend/ 裡面，用 image/rooms/檔名 就能直接讀取
        "image_url": f"../image/rooms/{filename}",
    })
   