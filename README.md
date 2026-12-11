# 第15組 管院小幫手
組員:許耘芯、卓柏睿、余采霏

管理學院服務平台，包含空間查詢、場地與物品借用、課程排課及帳號管理。

## 啟動後端

需要安裝 Python 和 PostgreSQL。

1. 建立 PostgreSQL 資料庫 `software_termend`，並匯入資料（見下方「SQL 匯入與匯出」）。
2. 複製 `backend/.env.example` 為 `backend/.env`，填入自己的 PostgreSQL 密碼。
3. 在專案根目錄執行：

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python backend\app.py
   ```

後端啟動後，API 位於 `http://127.0.0.1:5000`；可開啟 `http://127.0.0.1:5000/api/health` 確認狀態。

## 開啟首頁與前端

另開一個終端機，在專案根目錄執行：

```powershell
python -m http.server 5500 --directory frontend
```

使用瀏覽器開啟 `http://127.0.0.1:5500/index.html`。使用前請先啟動後端及 PostgreSQL。

| 頁面 | 用途 |
| --- | --- |
| `index.html` | 首頁；登入後選擇功能模組 |
| `login.html` | 登入或註冊帳號 |
| `searchings.html` | 瀏覽空間資訊與借用前須知 |
| `bookings.html` | 申請教室／物品借用及查看借用狀況 |
| `courses.html` | 查詢與管理課程排程 |
| `admin_users.html` | 管理帳號與角色（管理員使用） |

## SQL 匯入與匯出

`database_init.sql` 是資料表建立及初始資料 SQL。建立資料庫後，在專案根目錄執行：

```powershell
psql -U postgres -d software_termend -f database_init.sql
```

匯出資料庫結構及資料至 SQL 檔：

```powershell
pg_dump -U postgres -d software_termend -f database_export.sql
```
