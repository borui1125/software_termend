from datetime import datetime
from flask import Blueprint, request, jsonify
from db import get_conn

auth_bp = Blueprint("auth", __name__)

ROLE_MAP = {
    1: "Admin",
    2: "Teacher",
    3: "User",
}


def get_current_user(cur):
    """從請求標頭 X-User-Id 取得目前操作者資訊並驗證狀態"""
    user_id = request.headers.get("X-User-Id")
    if not user_id or not str(user_id).isdigit():
        return None
    cur.execute(
        """
        SELECT u.id, u.username, u.email, u.role_id, r.name AS role_name, u.status
        FROM users u
        LEFT JOIN roles r ON u.role_id = r.id
        WHERE u.id = %s
        """,
        (int(user_id),),
    )
    row = cur.fetchone()
    if not row:
        return None
    return {
        "id": row[0],
        "username": row[1],
        "email": row[2],
        "role_id": row[3],
        "role": row[4] or ROLE_MAP.get(row[3], "User"),
        "status": row[5],
    }


def require_admin(cur):
    """驗證操作者必須為已通過審核的管理員"""
    user = get_current_user(cur)
    if not user or user["status"] != "approved" or user["role_id"] != 1:
        return None
    return user


# ==========================================
# 1. 使用者註冊（預設 pending 待審核 + 單一信箱限制 + 退件可重新申請）
# ==========================================
@auth_bp.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = (data.get("password") or "").strip()
    phone = (data.get("phone") or "").strip()

    # 讀取前端選擇的身分（僅允許 2=Teacher 或 3=User，禁止自行註冊為 1=Admin）
    raw_role = data.get("role_id")
    role_id = int(raw_role) if str(raw_role) in ("2", "3") else 3

    if not username or not email or not password:
        return jsonify({"error": "帳號名稱、電子信箱與密碼皆為必填欄位"}), 400

    if len(password) < 6:
        return jsonify({"error": "密碼長度至少需要 6 個字元"}), 400

    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "請輸入有效的電子信箱格式"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        # 1. 先查詢此電子信箱是否已存在
        cur.execute("SELECT id, status FROM users WHERE LOWER(email) = %s", (email,))
        existing_email = cur.fetchone()

        if existing_email:
            # 若非退件狀態（pending 或 approved），禁止重複註冊
            if existing_email[1] != "rejected":
                return jsonify({"error": "此電子信箱已被註冊，每個信箱僅限申請一組帳號"}), 409

            # 若為退件狀態，檢查新填寫的帳號名稱是否與其他人的帳號衝突
            cur.execute(
                "SELECT id FROM users WHERE LOWER(username) = LOWER(%s) AND id != %s",
                (username, existing_email[0]),
            )
            if cur.fetchone():
                return jsonify({"error": "此帳號名稱已被其他使用者使用，請更換其他名稱"}), 409

            # 覆寫原本被退件的紀錄，重設為 pending 並清空舊退件理由
            cur.execute(
                """
                UPDATE users
                SET username = %s, password = %s, phone = %s, role_id = %s,
                    status = 'pending', admin_comment = NULL
                WHERE id = %s
                RETURNING id, username, email, role_id, status
                """,
                (username, password, phone or None, role_id, existing_email[0]),
            )
            new_user = cur.fetchone()
            conn.commit()
            return jsonify({
                "message": "已重新送出註冊申請！您的帳號目前為「待審核」狀態，需經管理員核准後方可登入使用。",
                "user": {
                    "id": new_user[0],
                    "username": new_user[1],
                    "email": new_user[2],
                    "role_id": new_user[3],
                    "role": ROLE_MAP.get(new_user[3], "User"),
                    "status": new_user[4],
                },
            }), 201

        # 2. 全新信箱註冊：檢查帳號名稱是否重複
        cur.execute("SELECT id FROM users WHERE LOWER(username) = LOWER(%s)", (username,))
        if cur.fetchone():
            return jsonify({"error": "此帳號名稱已被使用，請更換其他名稱"}), 409

        # 3. 寫入全新待審核帳號
        cur.execute(
            """
            INSERT INTO users (username, email, password, phone, role_id, status)
            VALUES (%s, %s, %s, %s, %s, 'pending')
            RETURNING id, username, email, role_id, status
            """,
            (username, email, password, phone or None, role_id),
        )
        new_user = cur.fetchone()
        conn.commit()

        return jsonify({
            "message": "註冊申請已送出！您的帳號目前為「待審核」狀態，需經管理員核准後方可登入使用。",
            "user": {
                "id": new_user[0],
                "username": new_user[1],
                "email": new_user[2],
                "role_id": new_user[3],
                "role": ROLE_MAP.get(new_user[3], "User"),
                "status": new_user[4],
            },
        }), 201
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"註冊失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 2. 使用者登入（攔截未通過管理員審核的帳號）
# ==========================================
@auth_bp.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    account = (data.get("username") or data.get("email") or "").strip()
    password = (data.get("password") or "").strip()

    if not account or not password:
        return jsonify({"error": "請輸入帳號（或電子信箱）與密碼"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT u.id, u.username, u.email, u.password, u.role_id, r.name, u.status, u.phone, u.avatar_url, u.admin_comment
            FROM users u
            LEFT JOIN roles r ON u.role_id = r.id
            WHERE LOWER(u.username) = LOWER(%s) OR LOWER(u.email) = LOWER(%s)
            """,
            (account, account),
        )
        row = cur.fetchone()

        if not row or row[3] != password:
            return jsonify({"error": "帳號或密碼錯誤，請重新確認"}), 401

        status = row[6]
        if status == "pending":
            return jsonify({
                "error": "您的帳號尚未通過管理員審核，暫時無法使用系統，請耐心等候管理學院辦公室核准。",
                "status": "pending",
            }), 403

        if status == "rejected":
            reason_text = f"\n退件／停用原因：{row[9]}" if row[9] else ""
            return jsonify({
                "error": f"您的帳號申請未通過管理員審核或已被停用，無法登入系統。{reason_text}\n如有疑問請洽管理學院辦公室。",
                "status": "rejected",
            }), 403

        role_name = row[5] or ROLE_MAP.get(row[4], "User")
        return jsonify({
            "message": "登入成功",
            "user": {
                "id": row[0],
                "username": row[1],
                "email": row[2],
                "role_id": row[4],
                "role": role_name,
                "status": status,
                "phone": row[7] or "",
                "avatar_url": row[8] or "",
            },
        })
    finally:
        cur.close()
        conn.close()


# ==========================================
# 3. 取得 / 更新個人資料（profile.html）
# ==========================================
@auth_bp.route("/api/users/<int:target_id>", methods=["GET"])
def get_user_profile(target_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        operator = get_current_user(cur)
        if not operator or operator["status"] != "approved":
            return jsonify({"error": "請先登入已通過審核的帳號"}), 401

        if operator["id"] != target_id and operator["role_id"] != 1:
            return jsonify({"error": "無權限查看其他使用者的個人資料"}), 403

        cur.execute(
            """
            SELECT u.id, u.username, u.email, u.phone, u.avatar_url, u.role_id, r.name, u.status, u.created_at
            FROM users u
            LEFT JOIN roles r ON u.role_id = r.id
            WHERE u.id = %s
            """,
            (target_id,),
        )
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "找不到該使用者"}), 404

        return jsonify({
            "id": row[0],
            "username": row[1],
            "email": row[2],
            "phone": row[3] or "",
            "avatar_url": row[4] or "",
            "role_id": row[5],
            "role": row[6] or ROLE_MAP.get(row[5], "User"),
            "status": row[7],
            "created_at": row[8].strftime("%Y-%m-%d %H:%M") if row[8] else "",
        })
    finally:
        cur.close()
        conn.close()


@auth_bp.route("/api/users/<int:target_id>", methods=["PUT"])
def update_user_profile(target_id):
    data = request.get_json(silent=True) or {}
    conn = get_conn()
    cur = conn.cursor()
    try:
        operator = get_current_user(cur)
        if not operator or (operator["id"] != target_id and operator["role_id"] != 1):
            return jsonify({"error": "無權限修改此帳號資料"}), 403

        cur.execute("SELECT id, email FROM users WHERE id = %s", (target_id,))
        existing = cur.fetchone()
        if not existing:
            return jsonify({"error": "找不到該使用者"}), 404

        new_email = (data.get("email") or existing[1]).strip().lower()
        new_phone = (data.get("phone") or "").strip()
        new_avatar = data.get("avatar_url")
        new_password = (data.get("password") or "").strip()

        # 若有修改信箱，一樣檢查單一信箱唯一性
        if new_email != existing[1].lower():
            cur.execute("SELECT id FROM users WHERE LOWER(email) = %s AND id != %s", (new_email, target_id))
            if cur.fetchone():
                return jsonify({"error": "此電子信箱已被其他帳號使用，每個信箱僅限綁定一組帳號"}), 409

        if new_password:
            if len(new_password) < 6:
                return jsonify({"error": "新密碼長度至少需要 6 個字元"}), 400
            cur.execute(
                """
                UPDATE users
                SET email = %s, phone = %s, avatar_url = COALESCE(%s, avatar_url), password = %s
                WHERE id = %s
                """,
                (new_email, new_phone or None, new_avatar, new_password, target_id),
            )
        else:
            cur.execute(
                """
                UPDATE users
                SET email = %s, phone = %s, avatar_url = COALESCE(%s, avatar_url)
                WHERE id = %s
                """,
                (new_email, new_phone or None, new_avatar, target_id),
            )

        conn.commit()
        return jsonify({"message": "個人資料已更新"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"更新失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


# ==========================================
# 4. 管理員專區：帳號列表、審核通過/退件、權限調整、刪除（admin_users.html）
# ==========================================
@auth_bp.route("/api/admin/users", methods=["GET"])
def admin_list_users():
    conn = get_conn()
    cur = conn.cursor()
    try:
        if not require_admin(cur):
            return jsonify({"error": "僅限管理員存取帳號管理功能"}), 403

        cur.execute(
            """
            SELECT u.id, u.username, u.email, u.phone, u.role_id, r.name, u.status, u.created_at, u.admin_comment
            FROM users u
            LEFT JOIN roles r ON u.role_id = r.id
            ORDER BY
                CASE u.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                u.id ASC
            """
        )
        users = []
        for row in cur.fetchall():
            users.append({
                "id": row[0],
                "username": row[1],
                "email": row[2],
                "phone": row[3] or "",
                "role_id": row[4],
                "role": row[5] or ROLE_MAP.get(row[4], "User"),
                "status": row[6],
                "created_at": row[7].strftime("%Y-%m-%d %H:%M") if row[7] else "",
                "admin_comment": row[8] or "",
            })
        return jsonify(users)
    finally:
        cur.close()
        conn.close()


@auth_bp.route("/api/admin/users/<int:target_id>/status", methods=["PUT"])
def admin_update_user_status(target_id):
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()
    admin_comment = (data.get("admin_comment") or "").strip()
    if new_status not in ("approved", "rejected", "pending"):
        return jsonify({"error": "無效的審核狀態"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        admin_user = require_admin(cur)
        if not admin_user:
            return jsonify({"error": "僅限管理員執行帳號審核"}), 403

        if admin_user["id"] == target_id and new_status != "approved":
            return jsonify({"error": "無法停用目前正在登入的管理員帳號"}), 400

        comment_to_save = admin_comment if new_status == "rejected" else None
        cur.execute(
            "UPDATE users SET status = %s, admin_comment = %s WHERE id = %s RETURNING username",
            (new_status, comment_to_save, target_id),
        )
        updated = cur.fetchone()
        if not updated:
            return jsonify({"error": "找不到該使用者"}), 404

        conn.commit()
        label = {"approved": "已核准通過", "rejected": "已退件停用", "pending": "已重設為待審核"}[new_status]
        return jsonify({"message": f"帳號「{updated[0]}」{label}"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"審核操作失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


@auth_bp.route("/api/admin/users/<int:target_id>/role", methods=["PUT"])
def admin_update_user_role(target_id):
    data = request.get_json(silent=True) or {}
    role_id = data.get("role_id")
    if role_id not in (1, 2, 3):
        return jsonify({"error": "無效的角色編號（1=管理員, 2=教師, 3=一般使用者）"}), 400

    conn = get_conn()
    cur = conn.cursor()
    try:
        admin_user = require_admin(cur)
        if not admin_user:
            return jsonify({"error": "僅限管理員調整使用者角色"}), 403

        if admin_user["id"] == target_id and role_id != 1:
            return jsonify({"error": "無法移除自己目前登入帳號的管理員權限"}), 400

        cur.execute("UPDATE users SET role_id = %s WHERE id = %s RETURNING username", (role_id, target_id))
        updated = cur.fetchone()
        if not updated:
            return jsonify({"error": "找不到該使用者"}), 404

        conn.commit()
        return jsonify({"message": f"已將「{updated[0]}」的角色調整為 {ROLE_MAP[role_id]}"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"角色更新失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()


@auth_bp.route("/api/admin/users/<int:target_id>", methods=["DELETE"])
def admin_delete_user(target_id):
    conn = get_conn()
    cur = conn.cursor()
    try:
        admin_user = require_admin(cur)
        if not admin_user:
            return jsonify({"error": "僅限管理員刪除帳號"}), 403

        if admin_user["id"] == target_id:
            return jsonify({"error": "無法刪除目前正在登入的管理員帳號"}), 400

        cur.execute("DELETE FROM users WHERE id = %s RETURNING username", (target_id,))
        deleted = cur.fetchone()
        if not deleted:
            return jsonify({"error": "找不到該使用者"}), 404

        conn.commit()
        return jsonify({"message": f"已刪除帳號「{deleted[0]}」"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": f"刪除失敗：{str(e)}"}), 500
    finally:
        cur.close()
        conn.close()