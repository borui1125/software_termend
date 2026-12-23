# 第15組 管理學院空間與教學平台 Spatial & Academic Portal
組員：許耘芯、卓柏睿、余采霏

管理學院服務平台，包含空間查詢、場地與物品借用、課程排課及帳號管理。
---

## 系統核心功能與預設測試帳號

* **空間查詢與導覽**：支援 B1 至 5 樓教室平面圖縮放檢視、關鍵字跨樓層搜尋、教室配備篩選與 360 度環景瀏覽。
* **場地與器材借用**：登入後可申請借用教室與器材，系統自動檢查課程衝堂、24 小時借用限制及器材庫存上限。
* **課程排課與查詢**：提供課程排程查詢與週日曆系統、拖拉調課、學生選課與休假日管理。
* **帳號與權限管理**：支援註冊審核與退件管理；管理員可管理帳號角色、新增／編輯教室資訊、上傳教室照片及在地圖上點選設定座標。

### 預設測試帳號

匯入 `database_init.sql` 後，系統已內建以下三組通過審核的測試帳號：

| 角色 | 帳號 (Username) | 電子郵件 (Email) | 密碼 | 狀態 |
| --- | --- | --- | --- | --- |
| 管理員 (Admin) | `admin` | `admin@ibs.ncnu.edu.tw` | `123456` | `approved` |
| 教師 (Teacher) | `teacher1` | `teacher1@ibs.ncnu.edu.tw` | `123456` | `approved` |
| 學生 (Student) | `student1` | `student1@ibs.ncnu.edu.tw` | `123456` | `approved` |

---

## 1. 啟動後端

系統需預先安裝 **Python** 與 **PostgreSQL**。

1. **建立資料庫並匯入資料：** 開啟 PostgreSQL 建立資料庫 `database_init`，並匯入專案根目錄下的 `database_init.sql`（詳細步驟見第 3 節）。
2. **設定資料庫連線密碼：** 複製 `backend/.env.example` 並重新命名為 `backend/.env`，在檔案內填入本機 PostgreSQL 密碼。
3. **建立虛擬環境並啟動 Flask 後端：** 在專案根目錄開啟終端機（PowerShell），依序執行以下指令：

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r backend/requirements.txt
   cd backend
   python app.py
   ```
![啟動後端](image/a.png)

後端啟動後，API 位於 `http://127.0.0.1:5000`；可開啟 `http://127.0.0.1:5000/api/health` 確認狀態。

## 2.開啟首頁與前端

啟動後端後，可直接使用瀏覽器開啟：

```text
http://127.0.0.1:5000/
```

如需另開前端靜態伺服器，也可在專案根目錄執行：

```powershell
python -m http.server 5500 --directory frontend
```

使用瀏覽器開啟 `http://127.0.0.1:5500/index.html`。使用前請先啟動後端及 PostgreSQL。

| 頁面 | 用途 |
| --- | --- |
| `index.html` | 首頁；登入後選擇功能模組 |
| `login.html` | 登入或註冊帳號 |
| `searchings.html` | 空間導覽總覽；查看借用前須知、選擇樓層或開啟 360 度環景 |
| `rooms.html?floor=<樓層>` | 查看指定樓層的平面圖與教室資訊；樓層參數可使用 `B1`、`1` 至 `5`，例如 `rooms.html?floor=5` |
| `panorama.html` | 瀏覽 360 度環景；可從特定教室連結開啟該空間環景 |
| `bookings.html` | 申請教室／物品借用及查看借用狀況 |
| `courses.html` | 查詢與管理課程排程 |
| `profile.html` | 查看及編輯個人資料、變更密碼 |
| `admin_users.html` | 管理帳號與角色（管理員使用） |

### 系統畫面預覽
<img width="350" height="297" alt="ccc" src="https://github.com/user-attachments/assets/0022c4f5-91d9-4008-b66f-3100d7cdbce6" />
<img width="350" height="290" alt="ddd" src="https://github.com/user-attachments/assets/f05cbebd-88ee-4507-92e6-0dfcd9a143d3" />
<img width="350" height="292" alt="aaa" src="https://github.com/user-attachments/assets/d2af821b-6df4-4291-9a17-eeffa1bf30b3" />
<img width="350" height="285" alt="bbb" src="https://github.com/user-attachments/assets/a75a7e5d-19c1-4f32-b681-1fedd6787b78" />
<img width="350" height="287" alt="eee" src="https://github.com/user-attachments/assets/63928b43-5257-49aa-8622-33e257006dbb" />



## 3.SQL 匯入與匯出

`database_init.sql` 是資料表建立及初始資料 SQL。建立資料庫後，在專案根目錄執行：

## 3.1.匯入資料庫結構及資料：
**方法 1：PowerShell**

在專案根目錄執行：

```powershell
psql -U postgres -d database_init -f database_init.sql
```

**方法 2：pgAdmin 4**

1. 打開 pgAdmin 4 後，點開 **Servers**，在 **Databases** 上按右鍵，點擊 **Create → Database**，輸入名稱 `database_init` 並建立。
2. 新增完成後，在 `database_init` 上按右鍵，點擊 **Query Tool**。
3. 點擊 **Open File**，選擇專案資料夾中的 `database_init.sql` 檔案。
4. 按下上方的 **Execute script** 或鍵盤 `F5`，即可成功匯入 SQL 檔案。

## 3.2.匯出資料庫結構及資料至 SQL 檔：
**方法 1：PowerShell**

```powershell
pg_dump -U postgres -d database_init -f database_export.sql
```

**方法 2：pgAdmin 4**

1. 打開 pgAdmin 4，對資料庫 `database_init` 按右鍵，選擇 **Backup...**。
2. 設定 **Format** 為 `Plain`，**Filename** 填入例如 `database_init.sql`。
3. 按下 **Backup**，完成後就會產生對應的 SQL 檔案。

---
## 4.組員分工

| 學號 | 姓名 | 負責內容 |
|---|---|---|
| 112213077 | 卓柏睿 | 模組1(管院空間查詢)、前端 UI/UX美化與互動架構設計、登入系統架構設計、模組B1~5樓平面圖置放、放大縮小功能 、360度環景、資料庫設計|
| 113213028 | 許耘芯 | 模組2(空間/物品預約借用)、帳號審核與退件管理、前後端 API 串接與防呆驗證、前端 UI/UX 美化與互動設計、管理員前後端、各部分優化（登入註冊、首頁至其他模組快捷鍵、個人檔案、搜尋功能、地圖與教室設定）、資料庫設計、bug檢查 |
| 113213018 | 余采霏 | 模組3(志願排課)、課程排課與週日曆系統：單堂與每週固定課程的新增、修改、刪除；週日曆顯示與拖拉調課；一鍵排定；學生選課與追蹤；國定假日及學校休假日管理、bug 檢查 |
