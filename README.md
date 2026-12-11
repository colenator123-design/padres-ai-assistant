# Padres AI Assistant｜教士 MLB 智能助理

一個以聖地牙哥教士（San Diego Padres）為主題的 AI 自動化專案。它會從 MLB 資料來源取得比賽、戰績、球員表現、名單、異動與官方新聞，透過 FastAPI 整理資料、本機 Ollama 產生繁體中文內容，再由 n8n 排程推送到 Discord。

專案的核心目標不是單純「呼叫一次 LLM」，而是建立一條可持續運作的 AI 工作流：自動蒐集資料、限制模型只能使用已取得的事實、驗證輸出、失敗時安全降級，最後主動把結果送到使用者每天會查看的 Discord。

## 專案特色

- 每日早報：昨日賽果、今日賽程、預定先發、戰績與追蹤球員表現
- 休賽季模式：球員異動、40 人名單、下一場比賽倒數及教士官方新聞
- Discord Slash Commands：使用者可隨時查詢，不必等待排程
- AI 問答：根據當次取得的 MLB 資料回答教士相關問題
- 自動排程：n8n 每日產生早報，每週一產生休賽季週報
- 零訂閱費：MLB 資料不需 API token，LLM 使用本機 Ollama
- 安全降級：Ollama 無法使用或輸出驗證失敗時，自動回傳確定性的模板內容
- 防止 AI 改寫事實：檢查球隊、球員與數字，避免模型產生錯誤戰績或比分
- 本機紀錄：使用 SQLite 保存產生與推播紀錄

## 系統架構

```mermaid
flowchart LR
    N[n8n 排程] -->|HTTP| API[FastAPI]
    D[Discord 使用者] -->|Slash Command| BOT[Discord Bot]
    BOT -->|內部 API| API

    API --> MLB[MLB Stats API]
    API --> RSS[Padres 官方 RSS]
    API --> O[本機 Ollama]
    API --> DB[(SQLite)]
    API -->|Webhook| D

    O -. 無法使用或驗證失敗 .-> F[固定模板降級]
    F --> API
```

### 資料流程

1. n8n 依照排程呼叫 FastAPI，或由 Discord Bot 接收使用者指令。
2. FastAPI 從 MLB Stats API 與教士官網 RSS 取得即時資料。
3. 程式先建立結構化的事實資料，再交給本機 Ollama 整理成繁體中文。
4. 驗證層比對球員名稱、球隊名稱與所有數字。
5. 驗證成功才採用 AI 內容；否則自動使用固定模板。
6. 結果寫入 SQLite，並透過 Discord Webhook 或 Bot 回覆。

## 技術棧

| 類別 | 技術 | 用途 |
| --- | --- | --- |
| Backend | Python、FastAPI、Pydantic | API、資料模型與驗證 |
| HTTP | HTTPX | 呼叫 MLB、RSS 與 Ollama |
| AI | Ollama、Qwen3 1.7B | 本機摘要與資料問答 |
| Automation | n8n Community Edition | 每日與每週排程、錯誤工作流 |
| Messaging | Discord Webhook、discord.py | 主動推播與 Slash Commands |
| Storage | SQLite | 執行及推播紀錄 |
| Deployment | Docker Compose | API 與 Bot 常駐執行 |
| Testing | pytest | 解析、驗證及訊息安全測試 |

## Discord 指令

| 指令 | 功能 |
| --- | --- |
| `/padres` | 顯示完整教士早報 |
| `/standings` | 顯示戰績、分區排名與勝差 |
| `/player` | 顯示 Machado、Tatis Jr. 或 Merrill 的昨日表現 |
| `/matchup` | 顯示今日對手與預定先發 |
| `/ask` | 根據目前取得的 MLB 資料回答問題 |
| `/transactions` | 查詢指定天數內的球員異動 |
| `/roster` | 顯示目前 40 人名單 |
| `/countdown` | 顯示下一場春訓或例行賽及倒數 |
| `/news` | 顯示教士官網最新新聞與原文連結 |
| `/weekly` | 立即產生休賽季週報 |

## API 端點

啟動後可在 <http://127.0.0.1:8001/docs> 使用 Swagger UI 測試完整 API。

| Method | Path | 說明 |
| --- | --- | --- |
| `GET` | `/health` | 容器健康檢查 |
| `GET` | `/api/status` | 顯示功能設定狀態，不回傳秘密值 |
| `GET` | `/api/brief` | 產生每日教士早報 |
| `POST` | `/api/deliver` | 產生並推送每日早報 |
| `POST` | `/api/ask` | 使用目前事實資料回答問題 |
| `GET` | `/api/transactions` | 查詢近期異動 |
| `GET` | `/api/roster` | 取得 40 人名單 |
| `GET` | `/api/countdown` | 取得下一場比賽與倒數 |
| `GET` | `/api/news` | 取得教士官網新聞 |
| `GET` | `/api/offseason-digest` | 產生休賽季週報預覽 |
| `POST` | `/api/deliver-weekly` | 產生並推送休賽季週報 |
| `POST` | `/api/errors` | 接收 n8n 錯誤工作流紀錄 |

範例：產生一份不使用 LLM 的歷史早報。

```bash
curl 'http://127.0.0.1:8001/api/brief?report_date=2025-09-29&team_id=135&use_llm=false'
```

## 快速開始

### 需求

- Python 3.11 以上
- [uv](https://docs.astral.sh/uv/)（本機開發）
- Docker Desktop（常駐執行 API、Bot 與自架 n8n）
- [Ollama](https://ollama.com/)（需要 AI 摘要與問答時）
- Discord 伺服器、Webhook；Slash Commands 另需 Discord Bot

### 1. 下載與設定環境

```bash
git clone https://github.com/colenator123-design/padres-ai-assistant.git
cd padres-ai-assistant
cp .env.example .env
```

`.env` 的預設內容已能執行預覽模式。Discord 的秘密值只填在本機 `.env`：

```dotenv
DEFAULT_TEAM_ID=135
DEFAULT_TEAM_NAME=聖地牙哥教士
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3:1.7b
DATABASE_PATH=data/mlb_brief.db
DISCORD_WEBHOOK_URL=
DISCORD_BOT_TOKEN=
DISCORD_GUILD_ID=
TRACKED_PLAYER_IDS=592518,665487,701538
```

> `.env` 已加入 `.gitignore`。請勿將 Discord Webhook URL 或 Bot Token 放入程式碼、Issue、README 或 commit。

### 2. 啟動本機 AI

```bash
ollama pull qwen3:1.7b
ollama serve
```

模型已下載時不需要再次執行 `pull`。沒有啟動 Ollama 也能使用專案，API 會自動回傳固定模板版本。

### 3A. 使用 Docker Compose

```bash
docker compose up -d --build
docker compose ps
```

這會啟動：

- `mlb-morning-brief-api`：FastAPI，僅綁定 `127.0.0.1:8001`
- `mlb-morning-brief-discord-bot`：Discord Slash Command Bot

關閉服務：

```bash
docker compose down
```

### 3B. 本機開發模式

```bash
uv sync
uv run uvicorn app.main:app --reload --port 8001
```

## Discord 設定

### Webhook：接收自動早報

1. 在 Discord 頻道設定中選擇「整合」→「Webhook」。
2. 建立 Webhook 並複製 URL。
3. 將 URL 寫入本機 `.env` 的 `DISCORD_WEBHOOK_URL`。
4. 重新建立容器：

```bash
docker compose up -d --force-recreate
```

如果沒有設定 Webhook，`POST /api/deliver` 與 `/api/deliver-weekly` 只會進入預覽模式，不會對外傳送訊息。

### Bot：啟用 Slash Commands

1. 到 [Discord Developer Portal](https://discord.com/developers/applications) 建立 Application。
2. 在 Bot 頁面建立 Bot 並取得 Token。
3. 使用 OAuth2 URL Generator 邀請 Bot，勾選 `bot` 與 `applications.commands`。
4. 開啟 Discord 開發者模式，複製伺服器 ID。
5. 將 Token 與伺服器 ID 寫入本機 `.env`。
6. 重新建立容器，Bot 會在啟動時同步指令。

## n8n 自動化

專案包含三個可匯入的工作流：

| 檔案 | 功能 |
| --- | --- |
| `n8n/mlb_daily_brief.json` | 每天 08:00 呼叫每日早報推送 |
| `n8n/mlb_offseason_weekly.json` | 每週一 08:00 呼叫休賽季週報推送 |
| `n8n/mlb_error_handler.json` | 接收工作流錯誤並寫入後端紀錄 |

匯入方式：

1. 啟動自架 n8n Community Edition。
2. 在 n8n 選擇 **Import from File**。
3. 先匯入錯誤工作流，再匯入每日與每週工作流。
4. 執行一次「手動測試」。
5. 確認 Discord 收到訊息後再啟用排程。

工作流使用 `http://host.docker.internal:8001` 呼叫宿主機 API，預設時區為 `Asia/Taipei`。休賽季週一的每日早報會自動略過，避免和週報重複推播。

## 測試

```bash
uv sync
uv run pytest
```

目前測試涵蓋：

- 比賽與戰績資料解析
- 追蹤球員 Box Score 解析
- 球員異動與 40 人名單解析
- 下一場比賽倒數
- RSS 新聞排序
- LLM 球隊名稱與數字驗證
- Discord 訊息長度及 `@everyone` 防護

## 專案結構

```text
mlb-morning-brief/
├── app/
│   ├── main.py              # FastAPI 路由與推播入口
│   ├── mlb_client.py        # MLB API、名單、異動、賽程及 RSS 解析
│   ├── models.py            # Pydantic 資料模型
│   ├── brief.py             # 確定性每日早報模板
│   ├── offseason.py         # 休賽季週報整合
│   ├── summarizer.py        # Ollama、提示詞與事實驗證
│   ├── discord_bot.py       # Discord Slash Commands
│   ├── discord_delivery.py  # Webhook 推播與訊息安全限制
│   └── storage.py           # SQLite 紀錄
├── n8n/                     # 可匯入的自動化工作流
├── tests/                   # pytest 測試
├── compose.yml
├── Dockerfile
├── pyproject.toml
└── .env.example
```

## 可靠性與安全設計

- **不信任 LLM 數字**：AI 回覆中的數字必須存在於結構化事實中，否則退回模板。
- **名稱白名單**：摘要只能使用 MLB 資料內已出現的球隊與球員名稱。
- **來源失效降級**：週報的其中一個來源暫時失效時，其餘區塊仍可產生；所有來源都失敗才回傳錯誤。
- **API Retry**：MLB 與 RSS 網路請求最多重試三次，使用指數退避。
- **秘密隔離**：Token、Webhook、本機資料庫和虛擬環境不進入 Git。
- **Discord 防濫用**：Webhook 禁止 mentions，並限制單則訊息長度。
- **本機綁定**：Docker API 預設只開放在 `127.0.0.1`，不直接暴露到區域網路。

## 成本

| 項目 | 費用 |
| --- | --- |
| MLB Stats API / Padres RSS | 免費、不需 token |
| Ollama 本機模型 | 免費，使用本機運算資源 |
| n8n Community Edition | 免費自架 |
| Discord Webhook / Bot | 免費 |
| FastAPI / SQLite / Docker | 免費開源工具 |

本機版本沒有固定訂閱費。電腦必須保持開機且 Docker、n8n 與 Ollama 正常運作，自動排程才會執行。

## 未來可以擴充

- 儲存每週 40 人名單快照，自動標出新增與移除球員
- 加入傷兵名單、農場新秀與交易截止日前後的事件追蹤
- 使用 Discord Embed 顯示比分卡與球員照片
- 加入快取，減少相同資料的重複請求
- 部署到雲端並加入反向代理、HTTPS 與監控

## 資料來源聲明

本專案為個人學習與作品集用途，並非 MLB 或 San Diego Padres 官方產品。比賽、名單與異動資料取自 MLB 提供的 Stats API；新聞標題與連結取自 MLB.com Padres RSS。使用者仍應遵守各資料來源與平台的服務條款。
