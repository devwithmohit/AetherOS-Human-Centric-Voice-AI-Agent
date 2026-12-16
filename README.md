# AetherOS — Human-Centric Voice AI Agent

AetherOS is a local-first, voice-capable AI assistant built on a clean, single-process **FastAPI + WebSocket** backend (`brain-server/`) paired with an **Electron + React** desktop client (`desktop-client/`).

> **Note:** Legacy microservices code is preserved on the `backup/legacy-microservices` branch.

---

## Architecture

- **`brain-server/`**: Unified FastAPI backend (port `8000`) with:
  - Async SQLite persistence (`aiosqlite`) for `sessions`, `chat_messages`, and `pending_approvals`
  - Fail-closed Human-in-the-Loop `SafetyGate` (`PENDING -> APPROVED / REJECTED`) and strict Windows system/registry/admin blocklist
  - Google GenAI (`google-genai`) reasoning with clean offline fallback
  - WebSocket `/ws` & `/ws/bridge`, plus REST endpoints `/health`, `/api/stt/transcribe`, `/api/tts/synthesize`, and `/api/bridge/status`
- **`desktop-client/`**: Electron + React + TypeScript UI connecting to `http://localhost:8000`

---

## Quick Start (Ubuntu / WSL2)

### 1. Backend (`brain-server/`)

Uses [`uv`](https://docs.astral.sh/uv/) for an isolated virtual environment (no global Python packages):

```bash
cd brain-server
uv venv
source .venv/bin/activate
uv pip install fastapi "uvicorn[standard]" pydantic pydantic-settings aiosqlite google-genai httpx pytest pytest-asyncio websockets python-multipart

# Optional: configure Gemini API key
cp .env.example .env

# Start the server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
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

On Windows 11 with WSL2 (or native Windows), `windows-bridge/` connects outbound to `brain-server` at `ws://127.0.0.1:8000/ws/bridge` for safe Windows UIAutomation and persistent WhatsApp Web automation:

1. **Start `brain-server`** (in WSL2 or Windows):
   ```bash
   cd brain-server && source .venv/bin/activate
   uvicorn app.main:app --host 127.0.0.1 --port 8000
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
