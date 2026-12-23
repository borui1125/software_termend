-- ==========================================
-- 1. 共用功能：角色與使用者資料表
-- ==========================================
CREATE TABLE IF NOT EXISTS roles (
    id SERIAL PRIMARY KEY,
    name VARCHAR(50) UNIQUE NOT NULL
);

INSERT INTO roles (name)
VALUES ('Admin'), ('Teacher'), ('User')
ON CONFLICT (name) DO NOTHING;

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    password VARCHAR(255) NOT NULL,
    phone VARCHAR(20),
    avatar_url TEXT,
    role_id INTEGER REFERENCES roles(id) DEFAULT 3,
    status VARCHAR(20) NOT NULL DEFAULT 'pending', -- pending(待審核), approved(已通過), rejected(已退件)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE users ADD COLUMN IF NOT EXISTS phone VARCHAR(20);
ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_url TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS admin_comment TEXT;

-- 預設測試帳號（密碼皆為 123456，預設已通過審核）
INSERT INTO users (username, email, password, role_id, status)
VALUES 
    ('admin', 'admin@ibs.ncnu.edu.tw', '123456', 1, 'approved'),
    ('teacher1', 'teacher1@ibs.ncnu.edu.tw', '123456', 2, 'approved'),
    ('student1', 'student1@ibs.ncnu.edu.tw', '123456', 3, 'approved')
ON CONFLICT (username) DO NOTHING;

-- ==========================================
-- 2. 模組一（空間查詢）與跨模組共用：教室空間表
-- ==========================================
CREATE TABLE IF NOT EXISTS rooms (
    id SERIAL PRIMARY KEY,
    room_code VARCHAR(50) UNIQUE NOT NULL,
    name VARCHAR(100) NOT NULL,
    department VARCHAR(100) DEFAULT '管理學院',    -- 管理單位
    floor VARCHAR(20),                           -- 樓層 (B1, 1F, 2F, 3F, 4F, 5F, 教A)
    capacity INTEGER DEFAULT 0,                  -- 容納人數
    equipment TEXT,                              -- 基本設備說明
    description TEXT,                            -- 教室詳細介紹
    panorama_url TEXT,                           -- 360 全景照片路徑或網址
    floor_plan_image TEXT,                       -- 對應樓層平面圖路徑
    map_x NUMERIC(5, 2),                         -- 教室在平面圖上的 X 座標百分比 (0~100)
    map_y NUMERIC(5, 2),                         -- 教室在平面圖上的 Y 座標百分比 (0~100)
    is_bookable BOOLEAN NOT NULL DEFAULT TRUE,   -- TRUE: 可借用/排課; FALSE: 行政/研究空間(僅供導覽)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 相容舊版資料表升級欄位
ALTER TABLE rooms ADD COLUMN IF NOT EXISTS department VARCHAR(100) DEFAULT '管理學院';
ALTER TABLE rooms ADD COLUMN IF NOT EXISTS floor VARCHAR(20);
ALTER TABLE rooms ADD COLUMN IF NOT EXISTS is_bookable BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE rooms ALTER COLUMN room_code TYPE VARCHAR(50);
ALTER TABLE rooms ADD COLUMN IF NOT EXISTS image_url TEXT;

-- 清除早期測試資料、已淘汰空間（管B24）與過去虛擬純物品假教室
DELETE FROM rooms WHERE room_code IN (
    '管201', '管302', '管405', '管B24教室',
    '管206教室', '管207教室', '管350小型研討室', '管432會議室',
    '管213個案教室', '管215個案教室', '管226巴菲特廳', '管228賈伯斯廳',
    '管241杜拉克廳', '管260大前研一廳', '管268史密斯廳', '管371寇斯廳',
    '管443第二會議室', '管427第三會議室', '管203教室', '管204教室',
    '管451小研討室', '管212教室', '管217小研討室', '管210教室',
    '管320小研討室', '管316小研討室'
);
DELETE FROM rooms WHERE name = '不佔用教室（純物品借用）';

-- 寫入最新完整管院與支援教室空間清單（共 45 筆，room_code 與 name 分離避免模組三重複顯示）
INSERT INTO rooms (room_code, name, department, floor, capacity, equipment, description, map_x, map_y, is_bookable)
VALUES 
    -- 5 樓（行政/教師研究空間，僅供空間查詢）
    ('管5003~5119', '教師研究室', '管理學院', '5F', 0, '教師個人研究設備', '管理學院五樓專任教師研究室區域', 50.0, 50.0, FALSE),

    -- 4 樓
    ('管457', '一般教室', '管理學院', '4F', 60, '投影機、投影布幕、資訊講桌、冷氣', '管理學院四樓中型一般教室', 32.0, 48.0, TRUE),
    ('管451', '研討室', '資管系', '4F', 20, '投影機、移動式白板1個、冷氣', '資管系小型研討室，適合專題討論', 48.0, 70.0, TRUE),
    ('管443', '一般教室（第二會議室）', '管理學院', '4F', 50, '投影機、布幕、擴大機、無線麥克風1支、桌上鵝頸麥克風12座、冷氣', '大型會議室暨一般教學空間', 48.0, 55.0, TRUE),
    ('管432', '國企系會議室', '國企系', '4F', 20, '投影機、投影布幕、無線網路、有線網路、玻璃白板、冷氣與電扇', '國企系小型會議室', 62.0, 28.5, TRUE),
    ('管431', '國企系辦公室（系辦）', '國企系', '4F', 0, '系務行政辦公設備', '國際企業學系系辦公室', 65.0, 32.0, FALSE),
    ('管429', '國企系主任辦公室', '國企系', '4F', 0, '行政辦公設備', '國際企業學系系主任辦公室', 68.0, 32.0, FALSE),
    ('管428', '國企系學會辦公室（會辦）', '國企系', '4F', 0, '學生會務設備', '國企系學會辦公室', 70.0, 35.0, FALSE),
    ('管427', '會議室（第三會議室）', '管理學院', '4F', 40, '投影機、布幕、冷氣', '管理學院四樓小型會議室', 48.0, 42.0, TRUE),
    ('管406', '國企系碩士生研究室(2)', '國企系', '4F', 0, '研究生座位與討論桌', '國企系碩士班研究生研究室(2)', 25.0, 35.0, FALSE),
    ('管405', '國企系碩士生研究室(1)', '國企系', '4F', 0, '研究生座位與討論桌', '國企系碩士班研究生研究室(1)', 22.0, 35.0, FALSE),

    -- 3 樓
    ('管371', '會議廳（寇斯廳）', '管理學院', '3F', 250, '投影機、布幕、影音環控系統、擴大機、無線麥克風4支、白板1個、資訊講桌、冷氣', '大型國際會議廳與演講廳', 52.0, 68.0, TRUE),
    ('管352', '默契咖啡', '管理學院', '3F', 42, '交誼桌椅、輕食吧台、冷氣、無線網路', '管院三樓複合式交流與活動空間', 66.0, 52.0, TRUE),
    ('管350', '國企系研討室', '國企系', '3F', 20, '投影機、移動式白板、冷氣', '適合專題小組討論與小型會議', 72.0, 38.0, TRUE),
    ('管331', '一般教室', '觀光系', '3F', 100, '投影機、布幕、資訊講桌電腦、冷氣', '觀光系大型一般教室', 42.0, 62.0, TRUE),
    ('管329', '一般教室', '經濟系', '3F', 60, '投影機、布幕、冷氣', '經濟系中型一般教室', 38.0, 55.0, TRUE),
    ('管328', '觀餐系研討室', '觀光系', '3F', 20, '投影機、布幕、會議桌椅、冷氣', '觀光休閒與餐旅管理學系研討室', 35.0, 50.0, TRUE),
    ('管320', '經濟系研討室', '經濟系', '3F', 15, '投影機、移動式白板1個、冷氣', '經濟系小型研討室', 30.0, 45.0, TRUE),
    ('管316', '經濟系會議室', '經濟系', '3F', 10, '白板、會議桌、冷氣', '經濟系小型會議室', 26.0, 40.0, TRUE),
    ('管312', '一般教室', '管理學院', '3F', 40, '投影機、布幕、冷氣', '管理學院三樓小型一般教室', 22.0, 36.0, TRUE),
    ('管305', '一般教室', '管理學院', '3F', 30, '投影機、布幕、冷氣', '管理學院三樓小型一般教室', 18.0, 32.0, TRUE),

    -- 2 樓
    ('管268', '會議廳（史密斯廳）', '管理學院', '2F', 270, '投影機、布幕、影音環控系統、擴大機、無線麥克風9支、白板2個、資訊講桌、冷氣', '管院最大型階梯演講與會議廳', 75.0, 68.0, TRUE),
    ('管260', '會議廳（大前研一廳）', '管理學院', '2F', 120, '投影機、布幕、資訊講桌、無線麥克風1支、冷氣、白板', '大型階梯會議廳', 68.0, 64.0, TRUE),
    ('管255', '會議室', '管理學院', '2F', 30, '投影機、布幕、會議桌椅、冷氣', '管理學院二樓中型會議室', 62.0, 58.0, TRUE),
    ('管241', '個案階梯教室（杜拉克廳）', '管理學院', '2F', 100, '投影機、布幕、資訊講桌、無線麥克風1支、冷氣', '大型馬蹄形個案教學階梯教室', 56.0, 62.0, TRUE),
    ('管228', '個案階梯教室（賈伯斯廳）', '管理學院', '2F', 80, '投影機、布幕、資訊講桌、無線麥克風1支、冷氣、擴大機', '個案教學階梯教室', 50.0, 62.0, TRUE),
    ('管226', '個案階梯教室（巴菲特廳）', '管理學院', '2F', 80, '投影機、布幕、資訊講桌、無線麥克風1支、冷氣', '個案教學階梯教室', 44.0, 62.0, TRUE),
    ('管217', '財金系研討室', '財金系', '2F', 20, '投影機、移動式白板、冷氣', '財金系小型研討室', 38.0, 48.0, TRUE),
    ('管215', '個案階梯教室', '管理學院', '2F', 100, '投影機、布幕2個、資訊講桌、無線麥克風2支、冷氣', '大型個案教學階梯教室', 34.0, 65.0, TRUE),
    ('管213', '個案教室', '管理學院', '2F', 50, '投影幕、布幕、無線麥克風1支、擴大機、冷氣', '小型個案討論教室', 25.0, 60.0, TRUE),
    ('管212', '一般教室', '財金系', '2F', 40, '投影機、手動式布幕、冷氣', '財金系小型一般教室', 28.0, 46.0, TRUE),
    ('管210', '一般教室', '經濟系', '2F', 40, '投影機、手動式布幕、冷氣', '經濟系小型一般教室', 31.0, 46.0, TRUE),
    ('管207', '一般教室', '國企系', '2F', 40, '投影機、手動式布幕、冷氣', '國企系小型一般教室', 35.5, 42.0, TRUE),
    ('管206', '一般教室', '國企系', '2F', 40, '投影機、手動式布幕、冷氣', '國企系小型一般教室', 40.0, 55.0, TRUE),
    ('管204', '一般教室', '資管系', '2F', 40, '投影機、手動式布幕、冷氣', '資管系小型一般教室', 22.0, 42.0, TRUE),
    ('管203', '一般教室', '資管系', '2F', 40, '投影機、手動式布幕、冷氣', '資管系小型一般教室', 19.0, 42.0, TRUE),

    -- 1 樓
    ('管115', '一般教室', '管理學院', '1F', 50, '投影機、布幕、資訊講桌、冷氣', '管理學院一樓中型一般教室', 45.0, 55.0, TRUE),
    ('管113', '一般教室', '管理學院', '1F', 50, '投影機、布幕、資訊講桌、冷氣', '管理學院一樓中型一般教室', 40.0, 55.0, TRUE),
    ('管112', '一般教室', '管理學院', '1F', 50, '投影機、布幕、資訊講桌、冷氣', '管理學院一樓中型一般教室', 35.0, 55.0, TRUE),

    -- B1 地下室
    ('管B15', '未來教室', '管理學院', 'B1', 40, '互動觸控大屏、群組討論螢幕、無線投影、冷氣', '智慧互動與創新教學未來教室', 42.0, 60.0, TRUE),
    ('管B11', '一般教室', '管理學院', 'B1', 100, '投影機、布幕、資訊講桌、無線麥克風、冷氣', '管理學院地下一樓大型教室', 55.0, 60.0, TRUE),

    -- 教學大樓（管院支援排課/借用教室）
    ('教A301', '一般教室', '教學大樓', '教A', 90, '投影機、布幕、資訊講桌、冷氣', '教學大樓三樓大型一般教室', 50.0, 50.0, TRUE),
    ('教A100', '一般教室', '教學大樓', '教A', 200, '雙投影機、布幕、資訊講桌、擴大機、冷氣', '教學大樓一樓大型階梯教室', 50.0, 50.0, TRUE),
    ('教A001', '一般教室', '教學大樓', '教A', 120, '投影機、布幕、資訊講桌、冷氣', '教學大樓地下一樓大型教室', 50.0, 50.0, TRUE),
    ('教A000', '一般教室', '教學大樓', '教A', 200, '雙投影機、布幕、資訊講桌、擴大機、冷氣', '教學大樓地下一樓大型階梯教室', 50.0, 50.0, TRUE)
ON CONFLICT (room_code) DO UPDATE SET
    name = EXCLUDED.name,
    department = EXCLUDED.department,
    floor = EXCLUDED.floor,
    capacity = EXCLUDED.capacity,
    equipment = EXCLUDED.equipment,
    description = EXCLUDED.description,
    map_x = EXCLUDED.map_x,
    map_y = EXCLUDED.map_y,
    is_bookable = EXCLUDED.is_bookable;

-- ==========================================
-- 3. 模組二（空間/物品預約借用）：物品、教室可借物品對照表與借用紀錄表
-- ==========================================
CREATE TABLE IF NOT EXISTS items (
    id SERIAL PRIMARY KEY,
    name VARCHAR(50) UNIQUE NOT NULL,
    total_quantity INTEGER NOT NULL DEFAULT 1
);

DELETE FROM items WHERE name IN ('教室鑰匙', '無線投影筆', 'HDMI轉接頭');

INSERT INTO items (name, total_quantity)
VALUES 
    ('教室鑰匙（含冷氣遙控器）', 15),
    ('無線簡報投影筆', 6),
    ('借用筆記型電腦', 4),
    ('HDMI / Type-C 轉接頭', 10),
    ('延長線（5公尺）', 6),
    ('白板筆與板擦組', 12)
ON CONFLICT (name) DO UPDATE SET
    total_quantity = EXCLUDED.total_quantity;

CREATE TABLE IF NOT EXISTS room_items (
    id SERIAL PRIMARY KEY,
    room_id INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    UNIQUE (room_id, item_id)
);

-- 規則 A：所有「開放借用」的教室都能借的通用物品
INSERT INTO room_items (room_id, item_id)
SELECT r.id, i.id FROM rooms r, items i
WHERE r.is_bookable = TRUE
  AND i.name IN (
    '教室鑰匙（含冷氣遙控器）',
    '白板筆與板擦組',
    '借用筆記型電腦',
    '無線簡報投影筆',
    'HDMI / Type-C 轉接頭'
)
ON CONFLICT DO NOTHING;

-- 規則 B：指定特定教室才能借的延長線
INSERT INTO room_items (room_id, item_id)
SELECT r.id, i.id FROM rooms r, items i
WHERE r.room_code IN ('管206', '管207', '管432', '管352', '管B15')
  AND i.name = '延長線（5公尺）'
ON CONFLICT DO NOTHING;

-- 借用申請主表（放寬 room_id 可為 NULL，支援純物品借用且不污染 rooms 資料表）
CREATE TABLE IF NOT EXISTS bookings (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    room_id INTEGER REFERENCES rooms(id) ON DELETE CASCADE,
    booking_date DATE NOT NULL,                  -- 借用日期
    start_time TIME NOT NULL,                    -- 開始時間
    end_time TIME NOT NULL,                      -- 結束時間
    purpose TEXT,                                -- 借用事由
    status VARCHAR(20) NOT NULL DEFAULT 'pending',        -- pending(待審核), approved(通過), rejected(退件)
    admin_comment TEXT,                                   -- 管理員審核意見
    handover_status VARCHAR(20) NOT NULL DEFAULT 'none',  -- none(未領用), borrowed(已借出), returned(已歸還)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE bookings ALTER COLUMN room_id DROP NOT NULL;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS borrowed_at TIMESTAMP;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS returned_at TIMESTAMP;

CREATE TABLE IF NOT EXISTS booking_items (
    id SERIAL PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL DEFAULT 1
);

-- ==========================================
-- 4. 模組三（志願排課）：課程排課與放假日資料表
-- ==========================================
CREATE TABLE IF NOT EXISTS courses (
    id SERIAL PRIMARY KEY,
    course_name VARCHAR(100) NOT NULL,           -- 課程名稱
    teacher_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL, -- 希望/指派的教室
    course_date DATE NOT NULL,                   -- 排課日期
    start_time TIME NOT NULL,                    -- 上課開始時間
    end_time TIME NOT NULL,                      -- 上課結束時間
    status VARCHAR(20) NOT NULL DEFAULT 'scheduled', -- wish(老師志願登記), scheduled(已排定)
    series_id VARCHAR(36),                       -- 每週固定課程系列編號
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE courses ADD COLUMN IF NOT EXISTS series_id VARCHAR(36);
CREATE INDEX IF NOT EXISTS idx_courses_series ON courses(series_id);
ALTER TABLE courses ADD COLUMN IF NOT EXISTS holiday_ok BOOLEAN NOT NULL DEFAULT FALSE; -- 放假日仍要上課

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

CREATE TABLE IF NOT EXISTS holidays (
    id SERIAL PRIMARY KEY,
    hdate DATE NOT NULL,
    name VARCHAR(100) NOT NULL,
    kind VARCHAR(10) NOT NULL DEFAULT 'school',
    UNIQUE (hdate, kind)
);

-- 有效課程：國定假日不上課（除非 holiday_ok）
CREATE OR REPLACE VIEW active_courses AS
SELECT c.* FROM courses c
WHERE c.holiday_ok OR NOT EXISTS (
    SELECT 1 FROM holidays h WHERE h.hdate = c.course_date AND h.kind = 'national'
);

-- 課程不可跨日：結束時間必須晚於開始時間（NOT VALID＝只檢查之後新增／修改的資料）
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_course_same_day') THEN
        ALTER TABLE courses ADD CONSTRAINT chk_course_same_day CHECK (end_time > start_time) NOT VALID;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_courses_date ON courses(course_date);
CREATE INDEX IF NOT EXISTS idx_courses_teacher ON courses(teacher_id);

-- 國定假日（2026–2027，含補假）。後端啟動時也會自動補上，這裡是為了直接匯入 SQL 的情況。
INSERT INTO holidays (hdate, name, kind) VALUES
    ('2026-01-01', '元旦', 'national'),
    ('2026-02-14', '春節連假', 'national'),
    ('2026-02-15', '小年夜', 'national'),
    ('2026-02-16', '除夕', 'national'),
    ('2026-02-17', '春節（初一）', 'national'),
    ('2026-02-18', '春節（初二）', 'national'),
    ('2026-02-19', '春節（初三）', 'national'),
    ('2026-02-20', '春節補假', 'national'),
    ('2026-02-21', '春節連假', 'national'),
    ('2026-02-22', '春節連假', 'national'),
    ('2026-02-27', '和平紀念日補假', 'national'),
    ('2026-02-28', '和平紀念日', 'national'),
    ('2026-04-03', '兒童節補假', 'national'),
    ('2026-04-04', '兒童節', 'national'),
    ('2026-04-05', '清明節', 'national'),
    ('2026-04-06', '清明節補假', 'national'),
    ('2026-05-01', '勞動節', 'national'),
    ('2026-06-19', '端午節', 'national'),
    ('2026-09-25', '中秋節', 'national'),
    ('2026-09-28', '教師節', 'national'),
    ('2026-10-09', '國慶日補假', 'national'),
    ('2026-10-10', '國慶日', 'national'),
    ('2026-10-25', '光復節', 'national'),
    ('2026-10-26', '光復節補假', 'national'),
    ('2026-12-25', '行憲紀念日', 'national'),
    ('2027-01-01', '元旦', 'national'),
    ('2027-02-04', '小年夜', 'national'),
    ('2027-02-05', '除夕', 'national'),
    ('2027-02-06', '春節（初一）', 'national'),
    ('2027-02-07', '春節（初二）', 'national'),
    ('2027-02-08', '春節（初三）', 'national'),
    ('2027-02-09', '春節補假', 'national'),
    ('2027-02-10', '春節補假', 'national'),
    ('2027-02-28', '和平紀念日', 'national'),
    ('2027-03-01', '和平紀念日補假', 'national'),
    ('2027-04-04', '兒童節', 'national'),
    ('2027-04-05', '清明節', 'national'),
    ('2027-04-06', '兒童節補假', 'national'),
    ('2027-04-30', '勞動節補假', 'national'),
    ('2027-05-01', '勞動節', 'national'),
    ('2027-06-09', '端午節', 'national'),
    ('2027-09-15', '中秋節', 'national'),
    ('2027-09-28', '教師節', 'national'),
    ('2027-10-10', '國慶日', 'national'),
    ('2027-10-11', '國慶日補假', 'national'),
    ('2027-10-25', '光復節', 'national'),
    ('2027-12-24', '行憲紀念日補假', 'national'),
    ('2027-12-25', '行憲紀念日', 'national'),
    ('2027-12-31', '元旦補假', 'national'),
    ('2028-01-01', '元旦', 'national')
ON CONFLICT (hdate, kind) DO NOTHING;
