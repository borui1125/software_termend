# 第15組 管院小幫手
組員:許耘芯、卓柏睿、余采霏

管理學院服務平台，包含空間查詢、場地與物品借用、課程排課及帳號管理。

## 1.啟動後端

需要安裝 Python 和 PostgreSQL。

1. 建立 PostgreSQL 資料庫 `database_init`，並匯入資料（見下方「SQL 匯入與匯出」）。
2. 複製 `backend/.env.example` 為 `backend/.env`，填入自己的 PostgreSQL 密碼。
3. 在專案根目錄執行：

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python backend\app.py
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
<img width="300" height="361" alt="b" src="https://github.com/user-attachments/assets/3f5644d9-8ba3-41da-9fc3-099c2e047199" />
<img width="300" height="356" alt="f" src="https://github.com/user-attachments/assets/cf279823-1d3b-481c-a3a0-bdf81c8a6985" />
<img width="300" height="353" alt="c" src="https://github.com/user-attachments/assets/9e09dc4d-795e-4ebd-b286-c09cea6c9250" />
<img width="300" height="341" alt="d" src="https://github.com/user-attachments/assets/2ac7750d-4c2d-4129-bf40-529af23d22f8" />
<img width="300" height="347" alt="e" src="https://github.com/user-attachments/assets/2620578c-290e-4c15-8ca8-de6f7bbf31f1" />
<img width="300" height="347" alt="螢幕擷取畫面 2026-12-12 232421" src="https://github.com/user-attachments/assets/3968056a-e060-475c-8349-6a1b730dd26c" />

## 3.SQL 匯入與匯出

`database_init.sql` 是資料表建立及初始資料 SQL。建立資料庫後，在專案根目錄執行：

## 3.1.匯出資料庫結構及資料至 SQL 檔：
方法1 powershell:

psql -U postgres -d software_termend -f database_init.sql

方法2 pgAdmin4:

打開pgAdmin4後，點開Servers，右鍵Database，右鍵create，再點擊Database，輸入名字"database_init"，新增完成後右鍵database_init，點擊Query Tool的Open File，選擇資料夾中的database_init.sql檔案，再按下上方的Execute script或F5即可成功匯入sql檔案。

## 3.2.匯出資料庫結構及資料至 SQL 檔：
方法1 powershell:

pg_dump -U postgres -d software_termend -f database_export.sql

方法2 pgAdmin4:打開 pgAdmin 4，對資料庫按右鍵，選擇："database_init"，右鍵選擇:"Backup"，設定：
Format：Plain
Filename：例如 database_init.sql，按下Backup，完成後就會產生database_init.sql。

## 4.組員分工
112213077卓柏睿 |
