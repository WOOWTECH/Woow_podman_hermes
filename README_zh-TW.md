# Woow Hermes Agent：rootless Podman（Quadlet + systemd）部署

[English](README.md) · **繁體中文**

[Hermes Agent](https://github.com/NousResearch/hermes-agent) 堆疊（gateway、含 chat TUI 的 dashboard、
webhook 接收器）以 rootless Podman
[Quadlet](https://docs.podman.io/en/v4.9.3/markdown/podman-systemd.unit.5.html) 單元在 `systemd --user`
下執行，映像由本倉庫建置且**不可變**。

> **Docker 或 podman-compose 使用者：** compose 部署（`deploy/podman/`）已移除。最後一版保留在 tag
> [`compose-final`](https://github.com/WOOWTECH/Woow_podman_hermes/tree/compose-final)
> （`git clone -b compose-final https://github.com/WOOWTECH/Woow_podman_hermes.git`）。該 tag 不再維護：
> 在 rootless podman 上沒有開機自復、dashboard 密碼預設為 `admin`，而且依賴 `deploy.sh` 去修改執行中的
> 容器。Kubernetes 請用 [Woow_k3s_hermes](https://github.com/WOOWTECH/Woow_k3s_hermes)。

## 這個版本為什麼存在

舊的部署方式是對**執行中的容器**跑 `deploy.sh`：apt 安裝 tmux、pip 安裝 `ddgs`、下載 OfficeCLI、在
`/opt/hermes` 內修補 MCP OAuth 程式碼、複製 skills — 而且多半接著 `2>/dev/null`，失敗看不見，容器一旦重建
就全部消失。在實際主機上 `podman diff hermes-agent` 回傳**零**行，沒有人能確認 MCP OAuth 修補是否真的生效。

現在所有動到映像的步驟都在建置期由 `container/Containerfile` 完成，錨點消失或下載內容改變都會**讓建置失敗**。
所有動到資料卷的步驟則由映像內的佈建腳本負責：開機時（`cont-init.d/020-woow-provision`、
`cont-init.d/03-woow-dotenv`），以及 gateway 健康後（`hermes-provision.service` → `/usr/local/bin/woow-provision`）。
全新資料卷第一次啟動時，`cont-init.d/05-woow-first-config` 會在 Dashboard 啟動前先做同樣的一次性設定寫入，
所以不會蓋掉剛開機就在 Dashboard 啟用的插件。映像 `v0.23.6-woow5` 之前建立的資料卷，換成新映像後第一次啟動時，
也由它在 Dashboard 啟動前補上缺少的預設值（只做一次）。

映像與佈建對齊 [Home Assistant add-on](https://github.com/WOOWTECH/Woow_ha_hermes_add_on)（Hermes core 0.23.6 候選版）：
相同的上游基底、修補、預設值與 Paseo 主機介面，只少了 HA 才有的部分（Ingress、Supervisor token 邊界）。
取自該 add-on 的檔案與雜湊列在 `container/patches/PROVENANCE`。

## 安裝內容

| 項目 | 名稱 | 說明 |
|---|---|---|
| Agent | `hermes-agent`（單元 `hermes-agent.service`） | `localhost/woow-hermes-agent:<tag>`，本機建置、`Pull=never`。gateway 8642、dashboard 9119、webhook 8644，預設發布在 127.0.0.1。 |
| 資料庫 | `hermes-postgresql`（單元 `hermes-postgres.service`） | `postgres:15.19`（digest 釘版），**不開主機埠**。 |
| 快取 | `hermes-redis`（單元 `hermes-redis.service`） | `redis:7.4.11-alpine`（digest 釘版），**不開主機埠**。 |
| 佈建 | `hermes-provision.service` | oneshot，`WantedBy=hermes-agent.service`：等待 `/health`，啟用一次 WOOWTECH tools/plugins（有 stamp），修正 model routes，並在鍵仍為空時寫入 web／webhook 預設值（只做一次，有 stamp）。全新資料卷，以及舊資料卷第一次用 woow5 以後的映像啟動時，`cont-init.d/05-woow-first-config` 已在 Dashboard 啟動前做完，這個服務不會再寫入。 |
| 網路 | `hermes` | 私有 bridge。 |
| Volume | `hermes-data`、`hermes-postgres-data`、`hermes-redis-data` | agent 狀態（SQLite、sessions、skills、memories）在 `hermes-data`。 |
| 設定 | `~/.config/hermes/hermes.env`（0600） | 供應商金鑰與公開 URL。 |
| 憑證 | podman secrets `hermes-api-server-key`、`hermes-webhook-secret`、`hermes-dashboard-password`、`hermes-dashboard-session-secret`、`hermes-postgres-password` | 安裝時產生；不再有 `admin`／`admin` 預設值。session secret 用來簽署 dashboard 登入，重啟後不會把人登出。 |

> **PostgreSQL 與 Redis 是對齊用的服務。** 本倉庫（以及先前的 compose 檔）都沒有給 agent 任何一方的連線
> 設定，實機上它們的資料卷是空的，agent 的狀態存在 `/opt/data` 的 SQLite。保留它們是為了與 k3s chart 對齊，
> 並以 `Wants=` 連接，因此永遠不會阻擋 agent 啟動。若確定不需要，請開 issue 討論移除。

## 需求

- 有 systemd 與 cgroup v2 的 Linux。已在 Ubuntu 24.04 測試。
- Podman 4.9 以上、rootless，另需 `curl` 與 `git`。
- 擁有容器的使用者需以一般登入工作階段操作，並啟用 linger（install.sh 會處理）。
- 建置約需 8 GB 磁碟（光是上游基底就約 2.8 GB），記憶體依 `WOOW_HERMES_MEMORY`（預設 6g；小主機用 3g 即可）。
- 預設需要空閒的 18642、19119、18644。資料庫與快取不開任何主機埠，因此主機上既有的
  `127.0.0.1:5432`／`6379` 不會衝突。

## 安裝

```bash
git clone https://github.com/WOOWTECH/Woow_podman_hermes.git
cd Woow_podman_hermes
scripts/install.sh                     # 第一次：建立 ~/.config/hermes/hermes.env 後停下讓你檢查
nano ~/.config/hermes/hermes.env       # 填一個供應商金鑰（或改用 --no-llm）與 dashboard 公開 URL
scripts/install.sh                     # 建置映像、產生單元、驗證、啟動、佈建、smoke
```

第一次會建置 `localhost/woow-hermes-agent:$(sed -n 's/^HERMES_IMAGE_TAG=//p' scripts/common.sh)`，約 5-15
分鐘；`WOOW_HERMES_BUILD_CPUS`（與 `nice`）可避免建置搶走其他服務的資源。

| 選項 | 作用 |
|---|---|
| `--no-llm` | `hermes.env` 不放供應商金鑰也能安裝（只裝平台，或供應商在 dashboard／`config.yaml` 設定）。 |
| `--accept-defaults` | 第一次執行時直接採用範例設定繼續。 |
| `--set KEY=VALUE` | 先寫入設定（可重複），例如 `--set WOOW_HERMES_MEMORY=3g`。 |
| `--no-build` / `--rebuild` | 略過建置（tag 必須已存在）／重新建置（舊映像保留為 `<tag>-prev`）。 |
| `--rotate-secrets` | 重新產生 API key、webhook secret、dashboard 密碼與 session secret 後重啟 agent；所有 API 用戶端、webhook 發送端與已儲存的登入都要跟著更新。 |
| `--dry-run` | 只產生與驗證、列出會變更的內容，不動任何東西。 |

重複執行 `install.sh` 是安全的：沒有變更時不會重啟任何東西。

## 設定

編輯 `~/.config/hermes/hermes.env`，再執行一次 `scripts/install.sh`。供應商金鑰、公開網址與額外環境變數也可以在
[Cockpit 設定頁](#cockpit-設定頁)修改。

| 鍵 | 預設 | 說明 |
|---|---|---|
| `HERMES_DASHBOARD_PUBLIC_URL` / `HERMES_BASE_URL` | `http://localhost:19119` | 瀏覽器開啟 dashboard 的精確 Origin（經 tunnel 時填其 `https://` Origin，不含路徑）。MCP OAuth callback 會回到這裡，Paseo 插件也只接受來自它的瀏覽器請求。兩行必須相同。見[公開網址與 HTTPS](#公開網址與-https)。 |
| `HERMES_PASEO_EXTRA_ORIGIN` | 空 | 選用：Paseo 的第二個精確 Origin，例如公開網址是 tunnel 時填 `http://127.0.0.1:19119`。見 [Paseo](#paseo)。 |
| `MINIMAX_API_KEY`、`OPENROUTER_API_KEY`、`LITELLM_API_KEY` | 空 | 供應商金鑰。`install.sh` 至少要其中一個；供應商若在 dashboard 或 `config.yaml` 設定，執行 `install.sh`（或 `upgrade.sh`）時加 `--no-llm`。`LITELLM_API_KEY` 是 [OpenAI 相容閘道](#litellm-等-openai-相容閘道)的金鑰。 |
| `GITHUB_TOKEN`、`MCP_*` | 空 | 選用的 GitHub 與 MCP 金鑰。 |
| `WOOW_HERMES_BIND` | `127.0.0.1` | 三個埠發布的位址；`all` 同時涵蓋 IPv4 與 IPv6。 |
| `WOOW_HERMES_PORT_GATEWAY` / `_DASHBOARD` / `_WEBHOOK` | `18642` / `19119` / `18644` | 主機埠。 |
| `WOOW_HERMES_MEMORY` / `WOOW_HERMES_CPUS` | `6g` / `3` | agent 容器的限制。 |
| `WOOW_HERMES_IMAGE_TARGET` | `slim` | `full` 會加上舊的 7 層工具鏈（見下）。 |
| `WOOW_HERMES_BUILD_CPUS` | 空 | 建置用的 `--cpuset-cpus`，例如 `0-2`。 |

供應商金鑰是「env 檔不放憑證」的唯一例外：它們由使用者提供、而且經常是空值，podman secret 無法表達空值。
所有自動產生的憑證都在 podman secret：

```bash
podman secret inspect --showsecret --format '{{.SecretData}}' hermes-dashboard-password   # 私人終端機
podman secret inspect --showsecret --format '{{.SecretData}}' hermes-api-server-key
```

Hermes 本身會把供應商金鑰寫進資料卷（`/opt/data/.env`，0600；OpenRouter 還會寫進 `config.yaml` 的 model
routes），dashboard TUI 就是從那裡讀取的。開機 hook `03-woow-dotenv` **只在 `hermes.env` 的值自上次啟動後
改變時**才寫入 `MINIMAX_API_KEY`、`OPENROUTER_API_KEY`、`LITELLM_API_KEY` 與 `GITHUB_TOKEN`，所以在 dashboard 改過的金鑰重啟後
仍會保留（0.20.0 每次開機都重寫整個檔案）。在設定頁清除金鑰（或從 `hermes.env` 刪掉那一行）後，下次啟動會移除
hook 寫入的副本，OpenRouter 也會把 model routes 裡同一把金鑰換成未設定；之後在 dashboard 改過的金鑰會保留，要在
dashboard 刪除。
由單元管理的 secrets 會從該檔移除，因為那裡的副本會蓋過 podman secret。

### Cockpit 設定頁

WOOWTECH Cockpit（「工具 → 應用軟體 → Hermes → 設定」）不必開終端機就能修改給使用者調整的設定，項目與
Home Assistant 外掛、PaaS 服務頁對齊。它以這個使用者身分執行 `scripts/settings.py`：共用的應用設定引擎
（協定 v2，逐位元組複製在 `scripts/lib/woow_app_settings.py`）加上 `config/settings.json` 的欄位清單。
Cockpit 依 `~/.config/hermes/package-dir` 找到套件。首次安裝停下來等待填寫設定時，
就會登記路徑，讓你能從頁面完成設定。升級則要等最後的煙霧測試通過才切換路徑。
失敗時保留原值，原先沒有這個檔案時也不會新增。

| 項目 | 存放位置 | 生效方式 |
|---|---|---|
| MiniMax、OpenRouter、LiteLLM API 金鑰；GitHub token | `hermes.env`（0600）的 `MINIMAX_API_KEY`、`OPENROUTER_API_KEY`、`LITELLM_API_KEY`、`GITHUB_TOKEN` | 重新啟動 `hermes-agent` |
| 儀表板公開網址（進階，需再次確認） | `HERMES_DASHBOARD_PUBLIC_URL` 與 `HERMES_BASE_URL`，一律相同 | 重新啟動 `hermes-agent` |
| 額外環境變數（進階） | `~/.config/hermes/hermes-extra.env`（0600），單元的第二個 `EnvironmentFile=` | 重新啟動 `hermes-agent` |

- 金鑰永遠不會顯示，留空表示不變更。選「清除」會刪掉 `hermes.env` 的那一行；重新啟動時 `03-woow-dotenv`
  會移除它寫進 `/opt/data/.env` 的副本（OpenRouter 也會移除 model routes 裡同一把金鑰）。之後在 dashboard
  改過的金鑰會保留，要在 dashboard 刪除。
- 公開網址必須是精確 Origin（`scheme://主機[:埠]`，不含路徑與結尾的 `/`），也就是 `install.sh` 檢查的格式。
  帶路徑前綴的網址（只用 OAuth）仍要手動寫進 `hermes.env`。
- 額外環境變數會傳給容器內的程序，與寫在 `hermes.env` 的 `MCP_*` 相同；兩個檔案有同名變數時以這個檔案為準。
  Omnigent 對話與聊天 TUI 只讀 `/opt/data/.env`，它們要用的金鑰請在 dashboard 設定。單元、映像或套件設定的名稱
  （`HERMES_*`、`WOOW_*`、`API_SERVER_*`、`GATEWAY_*`、`WEBHOOK_*`、供應商金鑰與映像自帶的變數）會被拒絕。
  這些值會以明文顯示在設定頁。
- 設定頁只用 `systemctl --user try-restart`：已停止的 Hermes 不會被啟動，下次啟動時才讀到新值。
- 換了 OpenRouter 金鑰，`fix-model-routes.py` 當初連同金鑰寫進 `config.yaml` 的舊版 `@openai:`／GLM model routes
  不會跟著更新，請在 dashboard 一併修改。

### LiteLLM 等 OpenAI 相容閘道

任何 OpenAI 相容端點（LiteLLM、vLLM、公司內部閘道）都能設成 Hermes 的具名供應商。照下面的方式宣告，**列出的
每個模型都會出現在 dashboard、ACP 用戶端與 Paseo 的模型清單**，以及 Omnigent 的模型清單；只設
`model.base_url` 則只會列出目前的模型。

1. 把金鑰放進 `hermes.env` 並套用（新的環境值要重建容器，`install.sh` 偵測到檔案變更會自動處理）：

   ```bash
   # ~/.config/hermes/hermes.env
   LITELLM_API_KEY=sk-...
   ```
   ```bash
   scripts/install.sh            # 或 scripts/upgrade.sh；若這是唯一的供應商請加 --no-llm
   ```

2. 宣告供應商與模型（資料卷中的 `config.yaml`；不必重啟，下一個 session 與執行中的 gateway 都會讀到）：

   ```bash
   podman exec hermes-agent hermes config set providers.litellm.name LiteLLM
   podman exec hermes-agent hermes config set providers.litellm.base_url https://litellm.example.com/v1
   podman exec hermes-agent hermes config set providers.litellm.key_env LITELLM_API_KEY
   podman exec hermes-agent hermes config set providers.litellm.models '["deepseek/deepseek-v4.1-flash","z-ai/glm-5.3-flash"]'
   podman exec hermes-agent hermes config set providers.litellm.discover_models false
   podman exec hermes-agent hermes config set model.provider custom:litellm
   podman exec hermes-agent hermes config set model.default deepseek/deepseek-v4.1-flash
   ```

   對應的 `config.yaml`：

   ```yaml
   model:
     provider: custom:litellm
     default: deepseek/deepseek-v4.1-flash
   providers:
     litellm:
       name: LiteLLM
       base_url: https://litellm.example.com/v1
       key_env: LITELLM_API_KEY
       models: [deepseek/deepseek-v4.1-flash, z-ai/glm-5.3-flash]
       discover_models: false
   ```

- base URL 以 `/v1` 結尾。`key_env` 只寫變數名稱，金鑰本身不進 `config.yaml`。
- `discover_models: false` 讓清單只有你宣告的模型。少了它，Hermes 會再查閘道的 `/models`，列出這把金鑰
  能用的**所有**模型（測試用的閘道有 85 個），宣告的排在前面。
- ACP 與 Paseo 中模型 ID 為 `custom:litellm:<model>`（顯示名稱是原本的模型 ID）。目前模型由
  `model.provider` + `model.default` 決定；在 Paseo 或 ACP 切換時用帶前綴的 ID。若還留著舊的 OpenRouter
  `base_url`，執行 `hermes config unset model.base_url`。
- 已在 `v0.22.5-woow3` 對 LiteLLM 閘道實測：ACP `session/new` 剛好列出兩個模型，兩者各自回覆提示
  （`stopReason: end_turn`）；Omnigent 的 catalog 也列出這兩個，並各自通過對話驗證。

### 公開網址與 HTTPS

`HERMES_DASHBOARD_PUBLIC_URL`（以及值相同的 `HERMES_BASE_URL`）要填**瀏覽器實際使用的 Origin**。經 Cloudflare
tunnel 或其他 HTTPS 反向代理時，填它的 `https://` Origin，例如 `https://hermes.example.com`：協定、主機，
非 443 才加埠號，不含路徑與結尾斜線。`install.sh` 會拒絕含帳密、query 或 fragment 的公開網址；非 loopback
主機使用純 `http`，或不是精確 Origin（路徑前綴可用於 OAuth，但 Paseo 不行）時會發出警告。

公開網址設成 HTTPS Origin 後，本機 loopback 的 dashboard 仍可使用（`tests/image-test.sh` P4）：dashboard 在容器
內綁定 `0.0.0.0`，因此 Hermes 0.23.6 接受任何 `Host`；cookie 依每個請求本身的協定設定，與公開網址無關；登入也沒有
Origin 檢查。所以 `http://127.0.0.1:19119`（或 `ssh -L`）與 `https://hermes.example.com` 都能登入，兩者是各自
獨立的 session。公開網址會改變的是：MCP OAuth callback 一律回到它，Paseo 插件也只接受它（加上
`HERMES_PASEO_EXTRA_ORIGIN`）。`localhost` 與 `127.0.0.1` 是不同的 Origin。

此時 dashboard 自己的登入就是 agent 前唯一的關卡：能連到 tunnel 的人都能嘗試密碼。請保持
`hermes-dashboard-password` 夠長（自動產生的即可），並考慮在 tunnel 前加上存取政策。

### Agent Connect（Paseo 協定）

映像內含直接取自 canonical 發布來源的 Paseo 主機介面（`container/vendor/paseo`，即
[hermes-paseo-plugin](https://github.com/WOOWTECH/hermes-paseo-plugin) `0.1.5-rc.5` 經審查的 `host/` 目錄，
雜湊見 `PROVENANCE.json`）。它保留 Hermes 0.23.6 原生 module launcher／PM bootstrap，讓已啟用的插件重載 dashboard，並在停用或移除前停止 daemon。rc5 起，從 dashboard 自己的網址關閉插件（停止、停用、移除）不必再設 `HERMES_PASEO_EXTRA_ORIGIN`。
插件本身**不隨映像附帶**：由使用者在 dashboard 安裝，升級也不會自動安裝或啟用。

需求：

- 從其他機器使用時需要 HTTPS 公開網址（Paseo 配對與模型登入都在瀏覽器進行）。介面接受 `http` Origin
  （和 Home Assistant 的區網用法相同），但非 loopback 主機用純 http 時 `install.sh` 會警告。
- agent 容器需能連到 GitHub（插件原始碼）、npm registry（Paseo runtime，首次使用時下載到 `/opt/data`，約一分鐘）
  以及官方 Paseo relay 與 Web 介面（`app.paseo.sh`）。
- Node.js 22.19 以上（插件的 `engines`）：映像內是 v26.12.1，建置時會檢查。

`install.sh`（或 `upgrade.sh`）之後的步驟：

1. **從公開網址**（或 `HERMES_PASEO_EXTRA_ORIGIN`）開啟 dashboard 並登入。
2. **Plugins** → *Git URL or owner/repo* 填 `WOOWTECH/hermes-paseo-plugin`；核對來源與權限提示後才安裝並啟用。
   要可重現地**新安裝**，請在本 repo 的 checkout 裡，以 Hermes 服務使用者和已審核 `0.1.5-rc.7` 的完整 commit SHA
   （不能用 tag；本 repo 只在 `docs/agent-connect-rc7-update.sh` 釘一次；rc.7 尚未發布，見程序文件）執行：

   ```bash
   ref=$(sed -n 's/^target=//p' docs/agent-connect-rc7-update.sh)
   podman exec --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data --workdir /opt/data \
     hermes-agent hermes plugins install WOOWTECH/hermes-paseo-plugin --ref "$ref" --enable
   ```

   既有 checkout 請先升到映像 `v0.23.6-woow4` 或更新版（目前是 `v1.1.2-woow1`），再依[rc7 分階段更新與回退程序](docs/agent-connect-rc7.md)處理：
   核對 canonical host／runtime pair，以私有 staging source 先準備新 runtime，確認成功**才停止**舊 daemon，再對同一個
   乾淨 checkout 執行 fast-forward。保留狀態、配對、所選標的、原有 admission／ledger，以及 r5／r4／r3／r2 回復資料。
   保留暫停／停用選擇；禁止 `plugins install --force` 或繞過 admission。rc7 runtime 固定為
   `0.11.2-r6-5f7513d7a894`，Paseo CLI／server 仍為 `0.11.2`；`0.17.4` 仍與 Hermes 不相容。

3. 點 **Agent Connect**。首次啟動會下載 Paseo runtime，請等頁面顯示已啟動。更新既有插件後請按 **重載 Dashboard**，載入已核對的新來源。
4. 產生配對連結，點 **開啟 Agent Connect**，在 Paseo 官方介面按 **Connect**。配對連結具有存取能力，請勿公開。新裝置請先新增
   project（**Add project → New directory**，父目錄 `/opt/data`）。
5. **New workspace**，選 project、Hermes、已登入的模型，再按 **Create**。

停用或移除插件請在 dashboard 的 Plugins 頁操作（主機介面會先停止 Paseo daemon）；從 CLI 移除前先執行
`/paseo stop`。狀態、配對與對話保存在 `/opt/data`。`503 INVALID_DASHBOARD_ORIGIN` 表示公開網址（或額外 Origin）
不是精確 Origin；`ORIGIN_DENIED` 表示瀏覽器的 Origin 兩者都不是。修正 `hermes.env` 後再執行
`scripts/install.sh`；不要關閉來源驗證。

### Omnigent

[Omnigent 插件](https://github.com/WOOWTECH/hermes-omnigent-plugin)（`0.1.0-rc.21`，Omnigent `0.20.0`）讓
這個 Hermes 連到 Omnigent server，在這台主機上執行 Omnigent 對話。與 Home Assistant 相同，它是**選用**的：
不隨映像附帶，升級也不會安裝或啟用它。

> **安全性。** Omnigent server 上每個能使用這台主機的帳號，都等於取得**這個 agent 容器裡的 shell**：
> Hermes 以容器的 `hermes` 使用者執行這些對話，可存取它的檔案（`/opt/data`：`.env` 裡的供應商金鑰、
> `config.yaml`、對話、Omnigent 登入 token）與網路。請用**專用、非管理者**的 Omnigent 帳號配對，且只用於
> 這台主機，並決定 server 上誰能使用它。**取消連結不會撤銷 server 端的授權**：它只清除本機登入，主機的註冊與
> 歷史仍留在 server（顯示離線）。`hermes-data` 的備份含插件的私有執行環境（約 0.6 GB）、Omnigent 登入 token
> 與主機識別，請當成機密保管。

在這個 stack 實測的需求：

- `/opt/data/omnigent-plugin` 約 **0.6–0.7 GB**（私有 uv、Python 3.12 與 Omnigent 0.20.0；安裝 25–35 秒）。
  需要連到 GitHub（插件原始碼）、PyPI（Omnigent）、`deb.debian.org`（Bubblewrap，解包到插件目錄）與
  Omnigent server。
- tmux ≥ 3.3：映像內為 3.5a。
- **直接執行。** Omnigent 發起的 Hermes 0.22 對話，只有在插件的「允許 Hermes 直接執行」同意
  （`sandbox=none`）下才能運作，與 Home Assistant 相同。沒有這項同意時，對話中的 Hermes 連不到 gateway，
  插件回報 `REQUIRED_TERMINAL_EXITED`（`Gateway inaccessible: profile_mismatch`），不論 Bubblewrap
  是否可用。容器就是 sandbox，與 Woow_podman_opendesign 相同：rootless（容器 root 是主機上的非特權 uid）、
  有記憶體與 CPU 上限，除 `hermes-data` volume 外沒有掛載主機路徑。它不是網路邊界：對話沿用容器的對外連線，
  也能連到 `hermes` 網路上的 `hermes-postgresql` 與 `hermes-redis`。
- **不需要任何 Podman 安全選項。** rootless Podman 中 Bubblewrap 能建立插件探測所需的 user namespace，
  所以配對面板**不會**停在 `SANDBOX_NAMESPACE_UNAVAILABLE`，也不會顯示直接執行的勾選框。Omnigent 自己的
  Bubblewrap sandbox（在新的 PID namespace 掛載新的 `/proc`）在這裡會失敗：
  `Can't mount proc on /proc: Operation not permitted`，因為 Podman 遮蔽了部分 `/proc`；只有
  `--security-opt unmask=/proc/*`（或 `unmask=ALL`／`systempaths=unconfined`）能解決，而且作用於容器內所有
  程序。它對 Hermes 沒有幫助（見上），所以 stack 不設定它。

安裝與配對：

1. 先設好可用的模型（例如 [LiteLLM 設定](#litellm-等-openai-相容閘道)）。金鑰必須在 `hermes.env`（或在
   dashboard 輸入）：Omnigent 的對話讀 `/opt/data/.env`，不讀容器環境變數。
2. Dashboard → **Plugins** → *Git URL or owner/repo*：`WOOWTECH/hermes-omnigent-plugin`，安裝並啟用。Hermes
   會警告 `custom (unreviewed) source`，這是非官方目錄來源的一般提示；若頁面另外顯示執行程序的 caution，處理方式同 Paseo。以 CLI 釘版安裝（完整 commit SHA，
   不能用 tag），新安裝請執行：

   ```bash
   podman exec --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data --workdir /opt/data \
     hermes-agent hermes plugins install WOOWTECH/hermes-omnigent-plugin \
     --ref 84e0c41ce91594908a53c91fcff09123ca92f626 --enable
   ```

   Hermes 0.22.5 再執行安裝命令不是更新。既有安裝須要求 tracked tree 乾淨，再把同一 checkout fast-forward；
   這樣不會換掉 Omnigent 的安裝身分：

   ```bash
   podman exec --user hermes --env HOME=/opt/data --env HERMES_HOME=/opt/data \
     --workdir /opt/data/plugins/hermes-omnigent hermes-agent sh -euc '
       test -z "$(git status --porcelain --untracked-files=no)"
       git fetch origin 84e0c41ce91594908a53c91fcff09123ca92f626
       git merge --ff-only FETCH_HEAD
       test "$(git rev-parse HEAD)" = 84e0c41ce91594908a53c91fcff09123ca92f626
     '
   ```

   使用 Omnigent 前先重載 Dashboard。Omnigent 絕不可用 `plugins install --force` 更新：替換 checkout 會建立新的
   安裝身分，必須重新登入並重新同意直接執行。
3. 由於這裡的面板沒有直接執行勾選框，請從主機配對：

   ```bash
   scripts/omnigent.sh pair --server https://omnigent.example.com --user hermes-host-1 --allow-direct-hermes
   ```

   它會重述上面的警告，要求輸入 `direct`，以不回顯的方式讀取密碼並經 stdin 交給插件。插件安裝執行環境、
   連線，並在真實 Hermes 對話回覆後才回報成功（`"reply": "OMNIGENT_CONNECTION_OK"`）。
4. `scripts/omnigent.sh status`、`catalog`（Omnigent 會提供的 Hermes 模型）、`verify [--model ID]`、
   `acceptance --chat`。配對在 `hermes-agent` 重啟後保留（主機約 20 秒內重新連線）。新登入，或停用後再啟用
   插件，都要重新執行 `pair`。

移除：`scripts/omnigent.sh disconnect`（或插件設定頁的 **取消連結**），再到 Plugins 頁移除插件。移除不會刪除
`/opt/data/omnigent-plugin`；先重啟 `hermes-agent`，再刪除該目錄
（`podman exec -u hermes hermes-agent rm -rf /opt/data/omnigent-plugin`）。

2026-11-06 以 `v0.22.5-woow3` 對本機 Omnigent 0.20.0 server（accounts 驗證）與 LiteLLM 實測：安裝、配對、
`catalog` 列出兩個模型、兩個模型各自 `verify`、`acceptance --chat`、重啟、取消連結。未涵蓋：瀏覽器面板（Plugins 頁、
配對面板）、遠端 HTTPS Omnigent server、Claude Code／Codex／Pi 引擎（映像內沒有）、Paseo 自己的模型選單（已測它
所讀取的 ACP 清單）。

## 映像

`container/Containerfile` 有兩個 target：

- **`slim`（預設）** — 釘版的上游基底，加上舊 `deploy.sh` 對執行中容器做的那些事：tmux、`hermes` CLI
  symlink、移除未用到的二進位與 skill 包、釘版的 `ddgs`、釘版並驗證校驗碼的 OfficeCLI、釘版的 superpowers
  skills 種子；並如同 HA add-on，加入上游已釘版內建的 Chromium／`browser_exec`，以及兩個建置期修補：
  `upstream-contract.py`（驗證原生的 dashboard 登入、MCP OAuth state／issuer 處理與無人值守 approval 路徑）與
  `scoped-prompt-gc.py`（刪除 session 時只回收該 session 參照的 system prompt，而不是所有未被參照的）。
  最後一個建置步驟會逐項驗證它們真的存在。
- **`full`** — `slim` 再加上舊 `docker/Dockerfile.hermes-agent` 的工具鏈（pandoc、texlive、CJK 字型、yq、
  gh、cloudflared 等）。podman 部署從未真的跑過它；gcloud、Playwright、httpie 與 yt-dlp 尚未移植。可用
  `WOOW_HERMES_IMAGE_TARGET=full` 選用。

```bash
scripts/build-image.sh                 # tag 不存在時才建置
scripts/build-image.sh --force         # 重新建置；舊映像保留為 <tag>-prev
tests/patch-anchors.sh                 # 對照釘版的上游 tag 檢查修補與上游契約
tests/image-test.sh                    # 在核定建置主機或 CI 以拋棄式容器測試映像
```

升級上游基底時，必須同時更新 `scripts/common.sh` 的 `HERMES_BASE` 與 `HERMES_IMAGE_TAG`，以及
`quadlet/hermes-agent.container` 的 `Image=`；CI 會檢查三者一致。tag 格式為 `<上游 tag>-woow<N>`。基底以
digest 釘在 `v0.23.6`，它已在自己的 dashboard OAuth 流程中轉送 RFC 9207 `iss`，因此舊的 `iss-callback.py`／
`iss-permissive.py` 修補已移除，MCP SDK 的 issuer 檢查也不再放寬：回傳不同 issuer 的 OAuth 伺服器必須修正其
metadata，之後重新連接該整合。

`tests/image-test.sh [IMAGE]` 不發布任何埠，分別以全新 volume、像 compose 堆疊留下的 uid 1000 volume，以及
HTTPS 公開網址啟動映像，檢查 s6、dashboard、佈建、`.env` 合併、登入在重啟後仍有效、approval gate、scoped prompt
GC，以及 Paseo 主機介面（權限降級、Origin、loopback 與 tunnel 登入、`INVALID_DASHBOARD_ORIGIN`）。`image-ci` 會建置舊版和候選映像，執行原資料升級及冷備份回復演練。請設定 `IMAGE_TEST_PREFIX`，讓它的容器與 volume 名稱不會和主機上其他東西衝突。

## 驗證

```bash
tests/smoke.sh           # 單元、健康、埠、dashboard 與 gateway 認證、內建工具、
                         # 不可變性（podman diff）、佈建 stamp、密碼外洩檢查
tests/smoke.sh --quick   # 只檢查單元、健康、埠與 /health
```

Dashboard 在 `http://127.0.0.1:19119/`（使用者 `admin`）；從其他機器請用
`ssh -L 19119:127.0.0.1:19119 <host>` 或 tunnel。Gateway 提供 OpenAI 相容 API
`http://127.0.0.1:18642/v1`，需帶 `Authorization: Bearer <hermes-api-server-key>`。

## 只更新 Cockpit 設定頁來源

這次套件更新可讓 Cockpit 直接讀取新版設定程式、使用說明及變更紀錄。工具只切換
`~/.config/hermes/package-dir`，不會停止 agent、重新載入單元或改動映像、環境檔與資料。
之後若在設定頁按「套用」，服務仍可能重新啟動。

原套件限以下兩個 Git 提交。請保留原目錄。

- `05b73f5ec4960b207a831936bf50ed9ff3180206`
- `2cb48215e3e63fd8d1498be6697bc31498af66e6`（v0.23.3-quadlet）

請使用原服務帳號，在同一家目錄另取一份乾淨的 Git 工作目錄。
來源壓縮檔缺少 Git 紀錄，無法用於這次切換。從核准的發行紀錄取得新版完整 40 碼提交 ID，
填入 `TARGET`。執行任何程式前先確認新目錄與這筆提交相符。從新版目錄執行唯讀檢查。

```bash
python3 -I -B scripts/cockpit-source.py --target-commit "$TARGET"
```

檢查通過後，另行確認服務健康、備份可回復，而且沒有備份、安裝、還原或設定作業正在進行。
若操作需要新冷備份，請先安排可中斷時段。完整升級仍依下方流程處理。
若只需切換設定頁來源，在同一命令末尾加上 `--apply` 執行，保存回傳的收據 ID。
重新開啟「工具 → 應用軟體 → Hermes → 設定」，確認六個欄位、新版說明與變更紀錄。
驗收時不必按「套用」。

如需回退，將成功切換的收據 ID 填入 `ID`，仍在同一新版目錄執行下列命令。

```bash
python3 -I -B scripts/cockpit-source.py --rollback "$ID"
```

回退只還原目錄指標。確認舊路徑與說明已恢復，保留新舊目錄及
`~/.local/state/hermes/cockpit-source/` 的收據。若任一命令失敗，先檢查指標、鎖、收據及在途作業。
不要覆蓋其他作業寫入的內容或刪鎖重試。

## 升級

保留舊目錄，在另一個目錄取出已驗收的版本，再從新目錄執行下列指令。
Cockpit 的 `~/.config/hermes/package-dir` 只記錄路徑。直接更新舊目錄會在檢查前改到原本的程式。

```bash
scripts/upgrade.sh                       # [--no-llm] [--set KEY=VALUE]... [--rebuild] [--no-backup]
```

備份、單元快照、建置、`install.sh`、smoke。`--no-llm`、`--set` 與 `--rebuild` 會傳給 `install.sh`：
`hermes.env` 沒有供應商金鑰、供應商設在 dashboard 或 `config.yaml` 時，請加 `--no-llm`。同一個主版本內（0.x 升 0.x、1.x 升 1.x）
失敗時放回原本的單元，也就回到先前的映像 tag（exit 1）。agent 會把 SQLite schema 向前遷移，跨 schema 變更的回復還需要用
`scripts/restore.sh` 還原升級前的封存檔。

**從 0.x 升到 1.x（例如 0.23.6 升 1.1.2）失敗時，不會自動退回。** 1.x 第一次開機已經把 `state.db` 和 `config.yaml`
遷移過了，舊映像直接跑在遷移後的資料上不是支援的組合（實測過：開得起來，但資料停在 1.x 的 schema 和設定）。
這時 `upgrade.sh` 會停掉 agent、把舊版的單元檔放回去但不啟動、印出下面這行指令，並以 exit 3 結束：

```bash
scripts/restore.sh --archive ~/.local/share/woow-backups/hermes/backup-<ts> --confirm-restore hermes
```

它會還原升級前的備份，再用舊版啟動；升級開始之後寫入的內容會遺失。因此 0.x 升 1.x 不能加 `--no-backup`
（exit 2，什麼都不改）。讀不到目前安裝的版本時，`upgrade.sh` 一律當成 0.x 升 1.x 處理。

**1.x 預設外掛（第一階段）。** Hermes 1.x 預設會自動安裝並啟用 `google`、`qqbot`、`weixin` 三個外掛，本套件第一階段不裝：
開機腳本 `cont-init.d/004-woow-hold-defaults` 先在每個 home 記成「已經給過」，上游就會略過。已經在用的 home
（設了 Gemini 供應商，或 `.env`／容器環境變數裡有 QQ、微信帳號）照上游的遷移裝上，功能不會消失。已經裝上的不會被動到；
要關掉用 `hermes plugins disable <名稱>`（不刪資料），之後想用再 `hermes plugins install <名稱>`。
想照上游行為，在 `hermes-extra.env` 設 `WOOW_HOLD_DEFAULT_PLUGINS=off`。容器執行中用 `hermes profile create` 新建的 profile
仍會被上游裝上。

## 備份與還原

```bash
scripts/backup.sh                      # 停止 agent、匯出 hermes-data、dump 對齊用資料庫
scripts/backup.sh --hot                # 不停止（SQLite 可能寫到一半）
scripts/restore.sh --archive ~/.local/share/woow-backups/hermes/backup-<ts> --confirm-restore hermes
```

## 解除安裝

```bash
scripts/uninstall.sh                             # 移除單元；保留 volume、secrets、設定
scripts/uninstall.sh --purge                     # 另外刪除它們，並先做最後備份
scripts/uninstall.sh --purge --purge-images      # 再移除本機建置的 agent 映像
```

`--purge` 是唯一會刪除資料的指令。

## 從 podman-compose 部署遷移

`scripts/migrate-legacy.sh` 會完整執行整個流程，並提供回復。

```bash
scripts/migrate-legacy.sh --dry-run        # 全部檢查，並說明本主機需要哪一種回復形式
scripts/migrate-legacy.sh --prepare-only   # env 檔、secrets、映像建置、熱備份
scripts/migrate-legacy.sh --yes            # 正式切換
scripts/migrate-legacy.sh --status         # 查看記錄
```

**三個 volume 都是原地沿用。** `quadlet/*.volume` 的 `VolumeName=` 由 `WOOW_HERMES_DATA_VOLUME`、
`WOOW_HERMES_POSTGRES_VOLUME`、`WOOW_HERMES_REDIS_VOLUME` 產生，遷移時會把它們設為 compose 時期的名稱
`podman_hermes-data`、`podman_postgres-data`、`podman_redis-data`。1.3 GB 的 agent 狀態完全不複製，
安裝後還會**驗證**沿用：比對每個 volume 的 mountpoint、`CreatedAt` 與 inode 是否與切換前一致。若單元仍用
預設名稱，這裡會出現全新的空 `hermes-data`，而這個比對正是用來抓出它。全新安裝則維持預設值。

它會拒絕而不是猜測的情況：容器不存在、未執行或已由 Quadlet 管理；volume 掛在本倉庫預期以外的位置；
另有執行中的容器在寫同一個 volume；agent 沒有發佈全部三個埠；埠發佈在多個位址；目標埠被非舊堆疊的程式占用；
PostgreSQL 主版本與釘版不符（沿用的叢集無法原地升主版本）；資料庫不回應 `pg_isready`；
`HERMES_DASHBOARD_PUBLIC_URL` 為空；單元已安裝；以及 `hermes.network` 被改成 compose 專案名稱（見下）。

所有耗時的工作都在**停機之前**完成：env 檔、secrets、映像建置（5–15 分鐘外加基底下載）、釘版的
`postgres` 與 `redis` 下載、`hermes` 資料庫的 `pg_dump -Fc` 與 `pg_dumpall --roles-only`、
三個 volume 的熱匯出、`podman inspect`、compose 檔，以及 capture 路徑下的回復副本。`--prepare-only`
就停在這裡。之後的切換才停止堆疊、做冷匯出、退役容器、標記設定政策（見下）、安裝、驗證沿用、
執行 `tests/smoke.sh`、與切換前快照比對，並印出**實測停機時間**。

### 有三件事會刻意改變

* **映像。** compose 堆疊跑的是 `docker.io/nousresearch/hermes-agent:latest`，然後用 `podman exec`
  修改執行中的容器：`deploy/podman/deploy.sh` 以 apt 安裝 tmux、用 uv 把 `ddgs` 裝進 agent venv、
  下載 OfficeCLI、在 `/usr/local/bin` 建立 symlink、`rm -rf` 掉 `/opt/hermes` 下的技能包，並修補其中
  兩個 Python 檔。Quadlet 堆疊改跑 `localhost/woow-hermes-agent:<tag>`，由釘 digest 的基底建置，
  上述全部烘進映像。腳本會回報兩邊的映像，並在確認提示中指出這項變更。舊容器裡的東西不會被讀回來 —
  那 42 MB 的可寫層是由建置重現，不是複製。
* **secrets 是沿用而非重新產生：** API key、webhook secret 與 dashboard 密碼都取自舊容器的環境，
  讓 API 客戶端、webhook 發送端與已儲存的登入繼續可用。`--rotate-secrets` 會改為產生新值並讓三者全部失效。
  資料庫密碼同樣取自舊容器，因為 PostgreSQL 只在 initdb 時讀 `POSTGRES_PASSWORD_FILE`：在沿用的叢集上，
  記錄的 secret 必須就是叢集既有的密碼。`--align-db-password` 會額外執行 `ALTER ROLE`。
* **設定政策是「標記」而非重新套用。** 除非 `/opt/data/.woow-policy-v1` 存在，
  否則 `hermes-provision.service` 會啟用 WOOWTECH 工具與外掛。`deploy.sh` 早已在這個 volume 上做過，
  而之後可能有人在 dashboard 改過設定，因此遷移會在 volume 閒置時寫入標記。`--reapply-config-policy`
  可略過標記，讓佈建再跑一次。（以前一起套用的 `sed` approval 政策已移除；見「安全性現況」。）

埠沿用 compose 堆疊原本發佈的設定，包含 `0.0.0.0`。事後在 `~/.config/hermes/hermes.env` 設
`WOOW_HERMES_BIND=127.0.0.1` 並重新執行 `scripts/install.sh` 即可收斂。

### compose 專案叫做 `podman`，它的網路也是

compose 檔位於 `deploy/podman/`，所以 podman-compose 推導出的專案名稱是 **`podman`**：volume 是
`podman_*`，網路是 **`podman_default`**。這個名稱看起來像 podman 自己的預設網路、不屬於任何應用 —
**但在 `woowtechopenclaw` 上它就是 hermes 堆疊的網路。** 把它當成殘留物刪掉會弄壞舊堆疊以及所有依賴它的回復。

volume 之所以沿用，是因為它們存放資料；網路不存資料，所以 `quadlet/hermes.network` 另建一個 `hermes`，
並保持 `podman_default` 不動。這是刻意的：沿用該名稱會讓 `podman_default` 進入本應用的 manifest，
接著 `scripts/uninstall.sh --purge` 就會刪掉它。若 `quadlet/hermes.network` 被改成該名稱，遷移會直接拒絕執行；
`tests/dryrun.sh` 會檢查沒有任何產生的單元帶有它；切換完成時也會警告觀察期內不要移除它。

### 回復形式（STANDARD 7a）

把舊容器改名並保持停止，只在沒有東西再啟動它們時才安全。使用者單元 `podman-restart.service` 會在開機時執行
`podman start --all --filter restart-policy=always`。`ql_rollback_strategy` 會問本主機：該單元是否啟用、
是否有舊容器的策略正好是 `always`：

| 回答 | 切換時的動作 | `--rollback` 的動作 |
|---|---|---|
| `rename` | `podman rename <name> <name>-legacy-<suffix>`，保持停止 | 改名回去並啟動 |
| `capture` | `ql_capture_container` 寫入備份，然後執行單純的 `podman rm`（絕不用 `rm -v`） | `ql_recreate_container` 以原本的重啟策略重建並啟動 |

在 `woowtechopenclaw` 上三個 hermes 容器都是 `unless-stopped`，不符合該過濾條件，因此目前走 rename 路徑。
capture 路徑在這裡仍然重要，而且正是需要 **`--commit`** 的那一個：`hermes-agent` 的可寫層是
**42 672 686 bytes、844 個檔案** — 恰好就是 `deploy.sh` 造成的變更 — 若 capture 後直接移除而不先 commit，
回復得到的會是缺少全部這些變更的容器。`scripts/common.sh` 因此把 `hermes-agent` 列在
`LEGACY_COMMIT_ALWAYS`；任何可寫層超過 `LEGACY_COMMIT_RW_BYTES`（1 MiB）的容器也會僅憑量測結果被 commit —
`hermes-postgresql`（1 087 119 bytes）就是這樣處理的。大小來自 `podman inspect --size`（`.SizeRw`）；
**`podman diff` 對線上的 `hermes-agent` 印出空物件，不能拿來替代。** `tests/rollback-model.sh` 固定了以上全部行為。

### 回復

```bash
scripts/migrate-legacy.sh --rollback
```

它會停止並移除 Quadlet 單元（**三個 volume、`podman_default` 與 secrets 都保留**），依切換當時採用的形式把
舊容器帶回來，先啟動資料庫與快取、再啟動 agent，並等待 `/health`。過程中不涉及資料還原：volume 是原地沿用、
從未被覆寫。備份目錄中的 `pg_dump` 與冷匯出只在資料庫損壞時才需要 —
在容器內以 `pg_restore -c -d hermes` 還原。

請注意舊堆疊**沒有任何 systemd 單元**，策略是 `unless-stopped`，不被 `podman-restart.service` 匹配：
重開機後它不會自己回來。這在遷移之前就已經如此 — Quadlet 正是這件事的解法。

### 觀察期結束後

移除 `hermes-*-legacy-<suffix>`（rename 路徑），或備份中的 `legacy-container/` 目錄與 commit 產生的
`localhost/woow-legacy/hermes-agent:*` 映像（capture 路徑）；封存備份目錄；最後才考慮 `podman_default`。
在那之前請保留 compose checkout。

## 安全性現況

Approvals 採用**上游預設值**：`approvals.mode: smart`，`approvals.cron_mode`／`approvals.unattended_mode: deny`，
所以來自 cron、OpenAI 相容 API 或 webhook（沒有人能核准）的危險指令會被拒絕（`tests/test-approval-gate.py`
在映像內驗證）。0.20.0 帶有一段本意是關閉 approvals、把 cron 改成 `yolo` 的 `sed`，但它從未匹配設定範本，
因此從未生效；本版將它移除而不是讓它生效（與 HA add-on 相同的決定）。既有的 `config.yaml` 保持原樣；
請在 dashboard（**Config**）調整。

仍然寬鬆、並在 `quadlet/hermes-agent.container` 中可見的：`GATEWAY_ALLOW_ALL_USERS=true` 與
`API_SERVER_CORS_ORIGINS=*`。`HERMES_DASHBOARD_INSECURE` 已移除：Hermes 0.23.6 會忽略它（設定時 dashboard
只記一行警告），非 loopback 的 dashboard 一律要登入。本堆疊新增的是：只在
loopback 發布、以產生的憑證取代 `admin`／`admin`、區網上的陌生人連不到 dashboard，以及穩定的 session 簽署。

agent 以容器 uid **1000**（`HERMES_UID`）執行，而不是上游預設的 10000（0.23.6 仍是 10000）：從 compose 堆疊沿用的
volume 屬於 1000，而 stage2 只做定點的擁有權修復（最上層目錄，加上固定清單內的子目錄與狀態檔），這種 volume
的其餘內容（例如 `plugins/`）會維持屬於 1000，10000 碰不到；在 v0.22.5 上 gateway 因此開機即失敗。
全新 volume 兩者皆可；維持同一個值也讓回復到 0.20.0 仍然可行。

## 檔案

```
container/Containerfile            映像：slim（對齊）與 full 兩個 target
container/patches/                 與 HA add-on 共用的建置期修補，及其 PROVENANCE
container/vendor/paseo/            Paseo 主機介面與 hermes 進入點（取自 HA add-on）
container/rootfs/                  映像內佈建：cont-init hooks 與 /usr/local/bin/woow-provision
container/fix-model-routes.py      冪等的 model route 修正，由 woow-provision 執行
quadlet/                           帶 @@VAR@@ 標記的單元；quadlet/render-vars 為白名單
systemd/hermes-provision.service   gateway 健康後執行 woow-provision 的 oneshot
config/hermes.env.example          ~/.config/hermes/hermes.env 的範本
config/settings.json               Cockpit 設定頁的欄位清單（應用設定協定 v2）
config/golden-config.yaml          參考設定（不會自動套用）
scripts/                           build-image、install、upgrade、uninstall、backup、restore、
                                   migrate-legacy、omnigent（選用的 Omnigent 插件）
scripts/legacy-common.sh           rename 與 capture 回復輔助函式、可寫層判斷、volume 沿用驗證
scripts/settings.py                Cockpit 設定頁的進入點（執行下方的引擎）
scripts/lib/                       內嵌的 quadlet-lib 與應用設定引擎（請勿修改；CI 會檢查雜湊）
tests/dryrun.sh                    產生單元 + Quadlet 4.9.3 dry-run + systemd-analyze verify（CI 與本機）
tests/patch-anchors.sh             對照釘版上游 tag 檢查修補與契約（CI）
tests/test-config-contract.py      靜態檢查映像／單元／佈建契約（CI）
tests/test-scoped-prompt-gc*.py    以上游節錄驗證 scoped prompt GC（CI）
tests/image-test.sh                以拋棄式容器啟動建好的映像（本機）
tests/test-approval-gate.py        映像內的無人值守 approval gate（由 image-test 執行）
tests/run-scoped-prompt-gc-image.py  以映像內的 SessionDB 驗證 scoped prompt GC（由 image-test 執行）
tests/smoke.sh                     主機上的安裝後檢查
tests/lint-repo.sh                 憑證掃描、映像釘版一致性、確認不再有 live mutation（CI）
tests/provisioning-test.sh         以真實 config 形狀驗證 fix-model-routes.py 的結束碼（CI）
tests/rollback-model.sh            以 tests/shims 驗證回復模型、可寫層判斷與沿用驗證（CI）
tests/resource-recreate.sh         在 systemd 之外被刪除的網路／volume 會重建（CI）
tests/install-flags.sh             upgrade.sh 傳遞的安裝選項、供應商金鑰檢查、--set 警告（CI）
tests/test-paseo-vendor.py         Paseo 主機介面的釘版與封裝（CI）
tests/test-paseo-origin.py         額外 Paseo Origin 的驗證，開機 hook、install.sh 與設定頁一致（CI）
tests/app-settings.sh              以 PATH 替身驗證 Cockpit 設定協定（CI）
tests/shims/                       podman 與 systemctl 測試替身；不會建立任何容器
docs/odoo-posting.md               原本放在 deploy/podman/SKILL.md 的 Odoo cron 筆記
docs/migration-rehearsal-toypark1234.md   遷移端對端預演的實際輸出
```

## 疑難排解

| 症狀 | 檢查 |
|---|---|
| 建置在某個修補錨點失敗 | 上游改動了程式碼：執行 `tests/patch-anchors.sh`，再更新 `container/patches/` 或釘版的基底。 |
| Dashboard 顯示 "No API key configured" | TUI 讀的是 `/opt/data/.env`，由開機 hook 從 env 檔合併寫入。設好 `MINIMAX_API_KEY` 後重啟 `hermes-agent.service`。 |
| `hermes.env` 改了金鑰卻沒生效 | 在 `hermes.env` 的值再次改變前，`/opt/data/.env` 裡 dashboard 的副本優先；請在 dashboard 修改，或改 `hermes.env` 後重啟。 |
| MCP OAuth 登入因 issuer 不符失敗 | Hermes 0.23.6 保留 MCP SDK 的 issuer 檢查，只有三種放寬：Figma 可以缺少 RFC 9207 的 `iss`（帶了不同的 `iss` 仍會失敗）；RFC 8414 授權伺服器 metadata 的 issuer 只差根路徑結尾斜線；路徑型伺服器從自己的 well-known 網址取得的 metadata 把 issuer 寫成它的 origin。其他情況：修正伺服器的 issuer metadata 後重新連接該整合。 |
| `hermes-provision.service` 失敗 | `journalctl --user -u hermes-provision.service -n 100`。它最多等 5 分鐘的 `/health`，agent 必須先健康。 |
| 升級後 TUI 看起來是舊的 | TUI 直接從映像（`/opt/hermes/ui-tui`）執行，新映像就是新 TUI；重新整理頁面。`/opt/data/.woow-image-version` 記錄最後開機此 volume 的映像。 |
| 少了某個以前 `deploy.sh` 會裝的工具 | 把它加進 `container/Containerfile` 後重建。依設計，現在不會再往執行中的容器安裝任何東西。 |
| 登出或重開機後單元消失 | `loginctl show-user $USER -p Linger` 必須是 `yes`。 |
| `install.sh` 或 `upgrade.sh` 停在 "no LLM provider key" | 在 `hermes.env` 放一個金鑰；供應商設在 dashboard 或 `config.yaml` 時改加 `--no-llm`。 |
| `hermes-agent` 起不來：`hermes-extra.env: no such file or directory` | 單元的第二個 env 檔被刪了。執行 `scripts/install.sh`，它會重新建立（空檔，0600）。 |
| Cockpit 設定頁說 Hermes 沒有設定 | 從這份 checkout 執行一次 `scripts/install.sh`：它會把 checkout 路徑記在 `~/.config/hermes/package-dir`。 |
| Omnigent 回報 `REQUIRED_TERMINAL_EXITED`（`profile_mismatch`） | 配對時沒有直接執行同意：執行 `scripts/omnigent.sh pair ... --allow-direct-hermes`（[Omnigent](#omnigent)）。 |
| Dashboard 正常，但 Omnigent 的 Hermes 回 401／沒有 API key | 金鑰只在容器環境變數裡。放進 `hermes.env`（`03-woow-dotenv` 會複製到 `/opt/data/.env`）後重啟。 |
| `unable to find network with name or ID hermes` | 網路在 systemd 之外被刪除（`podman system reset`、`podman network rm`），但 `hermes-network.service` 仍是 active。再執行一次 `scripts/install.sh`：它會重啟該單元與容器。以同樣方式消失的 volume 會以**空的**重建並發出警告，請用 `scripts/restore.sh` 還原。 |
| Paseo 顯示 `INVALID_DASHBOARD_ORIGIN` 或 `ORIGIN_DENIED` | 見 [Paseo](#paseo)：公開網址必須是瀏覽器網址列的精確 Origin。 |
| 容器開機時停止並顯示 `Invalid HERMES_PASEO_EXTRA_ORIGIN` | 修正 `hermes.env` 的值（scheme://host[:port]，不含路徑），再執行會先驗證它的 `scripts/install.sh`。 |

Hermes 0.23.6 候選版的原生升級、冷備份還原演練、資料與配對身分保存，以及通知伺服器／手機分開驗收，請見[升級指南](docs/upgrade-0.23.6.md)。`image-ci` 會建置舊版與候選映像並測試；此來源變更不發布映像，也不升級正式服務。
