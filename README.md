# AetherOS — Human-Centric Voice AI Agent

AetherOS is a local-first, voice-capable AI assistant built on a clean, single-process **FastAPI + WebSocket** backend (`brain-server/`) paired with an **Electron + React** desktop client (`desktop-client/`) and a native **Windows Accessibility + WhatsApp Web Bridge** (`windows-bridge/`).

> **Note:** Legacy microservices code is preserved on the `backup/legacy-microservices` branch.

---

## Architecture

- **`brain-server/`**: Unified FastAPI backend (port `8000`) with:
  - Async SQLite persistence (`aiosqlite`) for `sessions`, `chat_messages`, `pending_approvals`, and `pending_clarifications`
  - Fail-closed Human-in-the-Loop `SafetyGate` (`PENDING -> APPROVED -> EXECUTED / FAILED` or `REJECTED`) and strict Windows system/registry/admin blocklist
  - Real two-way voice via `edge-tts` (TTS) and `faster-whisper` (STT)
  - Google GenAI (`google-genai`) reasoning with clean offline fallback
  - WebSocket `/ws` & `/ws/bridge`, plus REST endpoints `/health`, `/api/stt/transcribe`, `/api/tts/synthesize`, and `/api/bridge/status`
- **`windows-bridge/`**: Native Windows UIAutomation + persistent Playwright WhatsApp Web agent connected to `/ws/bridge`
- **`desktop-client/`**: Electron + React + TypeScript UI connecting to `http://127.0.0.1:8000`

---

## Quick Start (Ubuntu / WSL2)

### 1. Backend (`brain-server/`)

Uses [`uv`](https://docs.astral.sh/uv/) for an isolated virtual environment (no global Python packages):

```bash
cd brain-server
uv venv
source .venv/bin/activate
uv pip install fastapi "uvicorn[standard]" pydantic pydantic-settings aiosqlite google-genai httpx pytest pytest-asyncio websockets python-multipart edge-tts faster-whisper

# Optional: configure Gemini API key or ENABLE_LOCAL_WHISPER=true
cp .env.example .env

# Bind to 0.0.0.0 so both WSL2 and the Windows host can connect
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Verify health:
```bash
curl http://127.0.0.1:8000/health
```

Run tests:
```bash
pytest -v
```

### 2. Desktop Client (`desktop-client/`)

Uses [`pnpm`](https://pnpm.io/):

```bash
cd desktop-client
pnpm install
pnpm dev
```

---

## Running on Windows Host (`windows-bridge/`)

On Windows 11 with WSL2 (or native Windows), `windows-bridge/` connects outbound to `brain-server` at `ws://127.0.0.1:8000/ws/bridge`:

- **WSL2 Mirrored Networking (Recommended):** Keep `BRAIN_WS_URL=ws://127.0.0.1:8000/ws/bridge` in `windows-bridge/.env`.
- **WSL2 Legacy NAT Networking:** Find your WSL2 IP (`hostname -I` inside WSL2) and set `BRAIN_WS_URL=ws://<WSL2_IP>:8000/ws/bridge` in `windows-bridge/.env` (requires `brain-server` bound to `0.0.0.0`).

1. **Start `brain-server`** (in WSL2 or Windows):
   ```bash
   cd brain-server && source .venv/bin/activate
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
2. **Start `windows-bridge`** on the Windows host (PowerShell):
   ```powershell
   cd windows-bridge
   .\start-windows.ps1
   ```
   - On first run, `start-windows.ps1` creates `windows-bridge\.venv` with `uv`, installs `uiautomation`, `pywinauto`, and Playwright Chromium, and launches the bridge.
   - Scan the WhatsApp Web QR code once; your session is persisted in `windows-bridge\.whatsapp-session\`.
3. **Start `desktop-client`**:
   ```bash
   cd desktop-client
   pnpm install && pnpm dev
   ```
