# AetherOS — Human-Centric Voice AI Agent

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Electron + React](https://img.shields.io/badge/Electron-React%2018-47848F?logo=electron&logoColor=white)](https://www.electronjs.org/)
[![Playwright](https://img.shields.io/badge/Playwright-WhatsApp%20Web-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](#license)

**AetherOS** is a local-first, voice-capable AI assistant engineered for Windows desktop automation and messaging with **fail-closed Human-in-the-Loop (HITL) safety controls**. It consolidates conversational reasoning, two-way voice synthesis/transcription, SQLite persistence, and native Windows UI/browser execution into three focused modules:

- **`brain-server/`**: Single-process FastAPI + WebSocket orchestrator (`aiosqlite`, `google-genai`, `edge-tts`, `faster-whisper`, and fail-closed `SafetyGate`).
- **`windows-bridge/`**: Native Windows host agent (`uiautomation` + persistent Playwright Chromium WhatsApp Web) with local `PolicyGuard` enforcement.
- **`desktop-client/`**: Electron + React + TypeScript desktop UI with queued TTS audio playback, barge-in recording, and interactive Action Confirmation Cards.

> **Legacy Branch:** Historical microservices code prior to the unified architecture refactor is preserved on `backup/legacy-microservices`.

---

## System Architecture

```mermaid
flowchart LR
    subgraph Client["desktop-client (Electron + React)"]
        UI["ChatWindow & Action Cards"]
        Audio["AudioService (HTML5 MP3 Queue + Mic)"]
        Store["Zustand Store (localStorage)"]
    end

    subgraph Brain["brain-server (FastAPI :8000)"]
        WS["WebSocket /ws & REST APIs"]
        STT["faster-whisper STT"]
        TTS["edge-tts MP3 Synthesis"]
        Agent["AgentOrchestrator (Gemini + Clarifications)"]
        Gate["SafetyGate (Fail-Closed HITL)"]
        DB[("SQLite (sessions, messages, approvals)")]
        BridgeMgr["BridgeManager (/ws/bridge)"]
    end

    subgraph Host["windows-bridge (Windows 11 Host)"]
        Guard["PolicyGuard (Blocklist + approval_token)"]
        UIA["WinAccessibilityDriver (UIAutomation)"]
        WA["PlaywrightWhatsAppBackend (.whatsapp-session)"]
    end

    Audio -- "POST /api/stt/transcribe (file)" --> STT
    UI <-- "WS /ws (messages, approvals, audio_base64)" --> WS
    WS --> Agent
    Agent --> TTS
    Agent --> Gate
    Gate <--> DB
    Agent --> BridgeMgr
    BridgeMgr <-- "WS /ws/bridge (execute / action_result / ping)" --> Guard
    Guard --> UIA
    Guard --> WA
```

---

## Repository Structure

```text
.
├── .gitignore
├── README.md
├── brain-server/                       # Unified FastAPI + WebSocket backend (port 8000)
│   ├── .env.example
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py                     # FastAPI lifespan, CORS, GET /health, WebSocket /ws
│   │   ├── config.py                   # Pydantic Settings (HOST=0.0.0.0, PORT=8000, Gemini, Whisper, TTS)
│   │   ├── database.py                 # Async SQLite setup + PRAGMA table_info schema migrations
│   │   ├── models.py                   # CRUD + atomic compare-and-set approval transitions
│   │   ├── safety_gate.py              # Fail-closed risk evaluation & Windows blocklist
│   │   ├── agent.py                    # Reasoning, Hinglish/EN parsing, clarifications & bridge dispatch
│   │   └── routers/
│   │       ├── voice.py                # POST /api/stt/transcribe & POST /api/tts/synthesize
│   │       └── bridge.py               # GET /api/bridge/status & WebSocket /ws/bridge (+10s heartbeat)
│   └── tests/
│       └── test_core.py                # 12 pytest unit & end-to-end integration tests
├── windows-bridge/                     # Windows UIAutomation & WhatsApp Web bridge
│   ├── .env.example
│   ├── pyproject.toml
│   ├── start-windows.ps1               # One-command Windows uv setup & launcher
│   ├── app/
│   │   ├── main.py                     # Outbound /ws/bridge client, heartbeat & command dispatcher
│   │   ├── config.py                   # Pydantic Settings (BRAIN_WS_URL, WHATSAPP_PROFILE_DIR, ALLOWED_APPS)
│   │   ├── policy_guard.py             # Windows settings/admin blocklist & approval_token enforcement
│   │   ├── accessibility/
│   │   │   ├── base.py                 # Abstract AccessibilityDriver, WindowInfo, UIElement schemas
│   │   │   ├── win_driver.py           # Native Win32 uiautomation driver with focus polling
│   │   │   └── mock_driver.py          # Deterministic mock driver for Linux/WSL2 CI
│   │   └── whatsapp/
│   │       └── playwright_bot.py       # Persistent Chromium WhatsApp Web + unread badge & header checks
│   └── tests/
│       └── test_bridge.py              # 4 pytest unit tests for PolicyGuard, WhatsApp & BridgeClient
└── desktop-client/                     # Electron + React + Tailwind + Zustand desktop client
    ├── package.json
    ├── electron-builder.yml
    ├── tsconfig.electron.json          # Compiles Electron main/preload to dist/electron/
    ├── vite.config.ts                  # Builds React renderer to dist/renderer/
    ├── electron/
    │   ├── main.ts                     # Secure BrowserWindow (contextIsolation: true), IPC API proxy
    │   ├── preload.ts                  # Context-bridged window.electron API
    │   └── tray.ts                     # System tray with safe icon fallback
    ├── public/
    │   ├── electron-test.html          # Electron preload & API diagnostic page
    │   └── assets/icons/               # App & tray PNG/ICO assets
    └── src/
        ├── App.tsx                     # Chat & Settings views, keyboard shortcuts (Ctrl+`, Ctrl+1/2)
        ├── store/appStore.ts           # localStorage-persisted settings, speaking & approval state
        ├── components/
        │   ├── ChatWindow.tsx          # Chat stream, Action Confirmation Cards & Clarification badges
        │   ├── VoiceVisualizer.tsx     # Real-time mic & TTS speaking waveform
        │   └── SettingsPanel.tsx       # Gateway/WS URL, TTS voice & auto-reconnect on save
        ├── hooks/
        │   ├── useVoiceRecording.ts    # Mic capture, VAD auto-stop & TTS barge-in
        │   └── useWebSocket.ts         # StrictMode-safe WebSocket lifecycle hook
        └── services/
            ├── api.ts                  # HTTP client (IPC proxy / fetch) for /health, STT, TTS
            ├── audio.ts                # Sequential HTML5 base64 MP3 playback queue
            └── websocket.ts            # /ws client with heartbeat & reconnect()
```

---

## Security & Human-in-the-Loop (HITL) Architecture

AetherOS enforces defense-in-depth across both the orchestration layer (`brain-server`) and the execution host (`windows-bridge`):

1. **Fail-Closed `SafetyGate` (`brain-server/app/safety_gate.py`)**
   - Unrecognized or sensitive actions (`WHATSAPP_SEND`, `SEND_EMAIL`, `OPEN_APPLICATION`, `CLOSE_APPLICATION`, `OS_ACTION`) default to `REQUIRE_APPROVAL`.
   - Critical and destructive actions (`SYSTEM_SHUTDOWN`, `FORMAT_DRIVE`, `ADMIN_COMMAND`, `WINDOWS_REGISTRY_EDIT`, `WINDOWS_SYSTEM_SETTINGS`, `WINDOWS_ADMIN_CONFIG`) and matching command/path patterns are immediately `BLOCK`ed.
2. **Atomic Compare-and-Set & Session-Scoped Approvals (`brain-server/app/models.py`)**
   - Sensitive actions persist a `PENDING` record in `pending_approvals` tied to the originating `session_id`.
   - Approvals/rejections verify `record.session_id == session_id` so one WebSocket client cannot resolve another session's `action_id`.
   - State transitions use an atomic SQLite compare-and-set query (`UPDATE pending_approvals SET status = ? WHERE action_id = ? AND status = 'PENDING'`) and verify `rowcount == 1`, preventing concurrent or duplicate execution.
   - After bridge dispatch, the record transitions to `EXECUTED` **only** when the bridge confirms success; if the bridge is disconnected, times out, or errors, the record transitions to `FAILED`.
3. **Host-Side `PolicyGuard` (`windows-bridge/app/policy_guard.py`)**
   - Rejects any action referencing `ms-settings:`, Control Panel, `regedit`, `taskmgr`, `cmd.exe`, `powershell.exe`, `pwsh.exe`, `runas`, UAC/admin tools, or system directories (`C:\Windows`, `C:\Program Files`, `System32`).
   - Enforces a non-empty `approval_token` for all state-mutating UI actions (`click_element`, `type_text`, `open_app`), while permitting read-only inspection (`list_windows`, `focus_window`, `inspect_elements`).
   - `WinAccessibilityDriver` polls up to 5 seconds for window visibility after `open_app` and verifies a non-desktop foreground window holds focus before sending `SendKeys` in `type_text`.
4. **WhatsApp Safety Controls (`windows-bridge/app/whatsapp/playwright_bot.py`)**
   - Verifies WhatsApp Web login readiness (detecting QR login prompts explicitly) and filters `read_unread_chats()` strictly by unread badge selectors.
   - `send_whatsapp_message()` refuses to send unless `approval_verified=True` and `approval_token` is present, and verifies that the active conversation header matches the target `contact_name` before typing.

---

## Prerequisites & Environment Configuration

### Supported Topologies
- **Hybrid WSL2 Ubuntu + Windows 11 Host (Recommended):** Run `brain-server/` inside WSL2 Ubuntu (bound to `0.0.0.0:8000`) and run `windows-bridge/` + `desktop-client/` natively on the Windows host.
  - **WSL2 Mirrored Networking:** `windows-bridge` connects to `ws://127.0.0.1:8000/ws/bridge`.
  - **WSL2 Legacy NAT Networking:** Run `hostname -I` in WSL2 and set `BRAIN_WS_URL=ws://<WSL2_IP>:8000/ws/bridge` in `windows-bridge/.env`.
- **Native Windows:** Run all three modules directly on Windows 11.

### System Tools
- **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/) (isolated `.venv` per Python module — zero global package installs)
- **Node.js 20+** and [`pnpm`](https://pnpm.io/) (for `desktop-client/`)
- **`ffmpeg`** (recommended on PATH when enabling local `faster-whisper` audio decoding)

### Environment Variables

#### `brain-server/.env.example`
| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_NAME` | `"AetherOS Brain Server"` | FastAPI application title |
| `HOST` | `0.0.0.0` | Bind host (`0.0.0.0` allows Windows host + WSL2 connections) |
| `PORT` | `8000` | HTTP and WebSocket port |
| `SQLITE_DB_PATH` | `brain_server.db` | SQLite database file path |
| `GEMINI_API_KEY` | *(empty)* | Google GenAI API key (falls back cleanly offline if unset) |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model ID used by `google-genai` |
| `ENABLE_LOCAL_WHISPER` | `false` | Enables lazy-loaded local `faster-whisper` STT when `true` |
| `WHISPER_MODEL_SIZE` | `base` | Whisper model size (`tiny`, `base`, `small`, etc.) |
| `TTS_DEFAULT_VOICE` | `en-IN-NeerjaNeural` | Default `edge-tts` voice (`en-IN-NeerjaNeural`, `en-US-GuyNeural`, `hi-IN-SwaraNeural`) |

#### `windows-bridge/.env.example`
| Variable | Default | Description |
| :--- | :--- | :--- |
| `BRAIN_WS_URL` | `ws://127.0.0.1:8000/ws/bridge` | WebSocket endpoint of `brain-server` |
| `WHATSAPP_PROFILE_DIR` | `.whatsapp-session` | Persistent Playwright Chromium profile directory |
| `USE_MOCK_DRIVER` | `false` | Forces `MockAccessibilityDriver` when `true` |
| `HEARTBEAT_INTERVAL_SECONDS` | `20` | Client idle WebSocket keepalive interval |

---

## Quickstart Guide

### 1. Start `brain-server/` (WSL2 Ubuntu or Windows)

```bash
cd brain-server
uv venv
source .venv/bin/activate   # On Windows PowerShell: .\.venv\Scripts\Activate.ps1
uv pip install fastapi "uvicorn[standard]" pydantic pydantic-settings aiosqlite google-genai httpx pytest pytest-asyncio websockets python-multipart edge-tts faster-whisper

cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Verify health:
```bash
curl http://127.0.0.1:8000/health
```

### 2. Start `windows-bridge/` (Windows Host PowerShell)

```powershell
cd windows-bridge
.\start-windows.ps1
```

On first launch, `start-windows.ps1` initializes `windows-bridge\.venv` via `uv`, installs `uiautomation`, `pywinauto`, and Playwright Chromium, and starts the bridge. Scan the WhatsApp Web QR code once; your session persists in `windows-bridge\.whatsapp-session\`.

### 3. Start `desktop-client/`

```bash
cd desktop-client
pnpm install
pnpm dev
```

---

## API & WebSocket Protocol Reference

### REST Endpoints (`brain-server`)
- **`GET /health`**: Checks SQLite connectivity and returns `200` (`{"status": "healthy", "version": "2.0.0", "database": "connected"}`) or `503`.
- **`POST /api/stt/transcribe`**: Accepts multipart upload under field `file` or `audio`. Returns `{"text", "transcript", "confidence", "language", "duration_ms", "bytes_received", "engine"}` (includes `"warning"` when `ENABLE_LOCAL_WHISPER=false`).
- **`POST /api/tts/synthesize`**: Accepts `{"text": "...", "voice": "en-IN-NeerjaNeural", "format": "mp3" | "base64"}`. Returns raw `audio/mpeg` bytes (`format="mp3"`) or `{"audio_base64", "voice", "content_type"}` (`format="base64"`).
- **`GET /api/bridge/status`**: Returns `{"connected": bool, "clients": int, "capabilities": ["ui_automation", "playwright_whatsapp"]}`.

### Client WebSocket (`/ws`)
- **Client -> Server:**
  - Chat / Voice turn: `{"type": "message", "text": "...", "voice_reply": true, "voice": "en-IN-NeerjaNeural"}`
  - Approval button: `{"type": "approve" | "reject", "action_id": "<uuid>", "voice_reply": true}`
  - Heartbeat: `{"type": "ping"}`
- **Server -> Client:**
  - Connection ack: `{"type": "connection", "status": "connected", "session_id": "..."}`
  - Assistant reply:
    ```json
    {
      "type": "assistant_message",
      "session_id": "...",
      "text": "...",
      "audio_base64": "...",
      "requires_approval": false,
      "action_id": null,
      "action_type": "GENERAL_CHAT",
      "risk_level": "low",
      "status": null,
      "clarification_needed": false,
      "blocked": false
    }
    ```

### Bridge WebSocket (`/ws/bridge`)
- **Server -> Bridge (`execute`):**
  ```json
  {
    "type": "execute",
    "request_id": "...",
    "command": "whatsapp_read | whatsapp_send | ui_action",
    "params": {},
    "approval_token": "<action_id_or_null>",
    "approval_verified": true
  }
  ```
- **Bridge -> Server (`action_result`):**
  ```json
  {
    "type": "action_result",
    "request_id": "...",
    "ok": true,
    "blocked": false,
    "data": {},
    "error": null
  }
  ```
- **Heartbeat:** `brain-server` sends `{"type": "ping"}` every 10s; `windows-bridge` replies with `{"type": "pong"}`.

---

## Testing & Verification

Run all verification suites in isolated environments:

```bash
# 1. Backend tests (12 tests)
cd brain-server
.venv/bin/pytest -v

# 2. Windows Bridge tests (4 tests — cross-platform via MockAccessibilityDriver)
cd ../windows-bridge
.venv/bin/pytest -v

# 3. Desktop Client TypeScript check & Vite + Electron build
cd ../desktop-client
pnpm exec tsc --noEmit
pnpm run build
```

---

## License

MIT
