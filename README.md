# AI產業知識轉譯與 No-Code 數位賦能平台

![系統架構](docs/architecture.png)

## 功能

**管理後台（`/`）**，以密碼保護：

| 模組 | 說明 |
|---|---|
| 網站規劃藍圖 | 即公開的網站規劃頁，嵌入後台使用（不限次數、不需 LINE 登入）：依店家資料產生整站藍圖 |
| AI SEO 生成 | SEO 標題、描述、H1、大綱、內文、內部連結；以 Google 搜尋結果預覽呈現 |
| AI 知識庫建立 | 上傳 Word／PDF／文字，自動切段並整理 FAQ |
| AI 客服問答 | 依知識庫回答（RAG）；向量服務不可用時自動改用關鍵字檢索；資料沒有的內容不亂答 |
| AI 教材生成 | 新人到職訓練、職務交接 SOP；講義版面（封面、單元卡片、標準作業流程、話術、檢核清單） |
| AI 產業知識整理 | 把零散資料整理成「產業知識卡」（概況、客群、營運重點、術語、FAQ、SEO 關鍵字、社群貼文、用語提醒、待補清單），每項標示來源；可存成產業模板供其他模組參考 |

**網站規劃頁（`/planner`）**，公開頁面，與後台第一個分頁相同：業主填寫店名、縣市、品牌風格、店家特色與所需功能，系統以 6 個小型平行呼叫產生整站藍圖（5 色配色、各頁文案、FAQ、社群貼文、Google 搜尋結果預覽、教材大綱），並給予藍圖編號；可下載圖片或透過 LINE 傳送申請。

**共通設計**

- 每次呼叫有逾時上限，失敗時自動改用備援模型；長篇內容自動改用串流輸出，避免閘道約 2 分鐘的逾時。
- 受廣告法規規範的產業（`planner_routes.json` 的 `regulated_keywords`）會在生成後檢查療效、功效等字詞，違規時重寫或移除。
- 所有模型輸出統一轉為繁體中文（臺灣用語），並把 LaTeX 符號換成一般字元。
- 模型名稱自動轉小寫（部分端點只接受小寫，`MODEL_NAME_LOWER=0` 可關閉）。

## 安裝與啟動

需要 Python 3.10 以上，以及一個 OpenAI 相容的 chat completions API（例如 vLLM 或其他相容服務）。

```bash
git clone https://github.com/antipode-model/AI_Model.git
cd AI_Model
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env
```

編輯 `.env`，至少填入：

| 設定 | 說明 |
|---|---|
| `API_URL` | chat completions 端點 |
| `API_KEY` | 金鑰（以 `X-API-KEY` 標頭送出） |
| `APP_PASSWORD` | 管理後台密碼 |
| `EMBED_URL`、`RERANK_URL` | 選填；不填時知識庫改用關鍵字檢索 |

啟動：

```bash
set -a; . ./.env; set +a
venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
```

打開 `http://127.0.0.1:8000/`（管理後台）與 `http://127.0.0.1:8000/planner`（網站規劃頁）。

正式部署可參考 `ai-platform.service`（systemd），前面再加上 Caddy 或 Nginx 提供 HTTPS。`.env` 的 `ADMIN_PATH` 可以把後台換到不易猜到的網址。

## 設定檔

| 檔案 | 用途 |
|---|---|
| `.env` | API、密碼、規劃頁文字、LINE 登入等（範例見 `.env.example`） |
| `models.json` | 各模組預設模型（`routing`）與可選模型清單；存檔即生效 |
| `planner_routes.json` | 規劃頁的功能選項與 `regulated_keywords` |
| `templates/` | 版型模板：網站每個區塊的文案欄位定義，藍圖依此產生各頁文案 |

執行時產生的資料（知識庫、規劃頁申請紀錄、產業模板、使用紀錄）存放在 `data/`，不在本儲存庫內，也不應上傳。

## 其他目錄

| 目錄 | 內容 |
|---|---|
| `static/` | 管理後台、網站規劃頁與藍圖模擬頁面 |
| `prompts/` | SEO、員工訓練講義、產業知識卡的提示詞範本（與 `app.py` 內使用的相同） |
| `datasets/` | 虛構範例：規劃頁輸入資料、兩份店家知識庫（Word 與文字版） |
| `docs/` | 系統架構圖 |

## 注意

- 本儲存庫所有店家資料皆為虛構，不含真實店家或個人資料。
