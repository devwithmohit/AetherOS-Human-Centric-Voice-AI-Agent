import { app, BrowserWindow, globalShortcut, ipcMain, net } from 'electron';
import * as path from 'path';
import * as fs from 'fs';
import { setupTray } from './tray';
import { MicrophoneManager } from './audio/microphone';
import { AudioPlayer } from './audio/player';
import * as os from 'os';
import * as http from 'http';
import * as https from 'https';

// Debug logging utility - use OS temp dir for cross-platform compatibility
const DEBUG_LOG_PATH = path.join(os.tmpdir(), 'electron-automation.log');

function initDebugLog() {
  try {
    // Clear old log
    if (fs.existsSync(DEBUG_LOG_PATH)) {
      fs.unlinkSync(DEBUG_LOG_PATH);
    }
    console.log('🚀 Debug logging initialized');
    console.log(`📁 Log file: ${DEBUG_LOG_PATH}`);
    debugLog('🚀 Debug logging initialized');
    debugLog(`📅 ${new Date().toISOString()}`);
  } catch (error) {
    console.error('Failed to init debug log:', error);
  }
}

function debugLog(...args: any[]) {
  const timestamp = new Date().toISOString().substring(11, 23);
  const message = `[${timestamp}] ${args.map(a =>
    typeof a === 'object' ? JSON.stringify(a, null, 2) : String(a)
  ).join(' ')}`;

  // Always write to console for immediate feedback
  console.log(...args);

  // Also write to file for persistence
  try {
    fs.appendFileSync(DEBUG_LOG_PATH, message + '\n');
  } catch (error) {
    // Silently fail if can't write
  }
}

function closeDebugLog() {
  debugLog('🛑 Closing debug log');
}

let mainWindow: BrowserWindow | null = null;
let microphoneManager: MicrophoneManager | null = null;
let audioPlayer: AudioPlayer | null = null;

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 800,
    minWidth: 900,
    minHeight: 600,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      nodeIntegration: false,
      contextIsolation: true,
    },
    frame: true,
    titleBarStyle: 'default',
    backgroundColor: '#0f172a', // slate-950
    show: false, // Don't show until ready
  });

  // Load the app
  if (process.env.NODE_ENV === 'development') {
    mainWindow.loadURL('http://localhost:3000');
    mainWindow.webContents.openDevTools();
  } else {
    mainWindow.loadFile(path.join(__dirname, '../renderer/index.html'));
  }

  // Show window when ready
  mainWindow.once('ready-to-show', () => {
    mainWindow?.show();
  });

  // Handle window close
  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  // Setup system tray
  setupTray(mainWindow);
}

// App lifecycle
app.whenReady().then(() => {
  // Initialize debug logging
  initDebugLog();

  // Initialize audio managers (must be after app.whenReady for IPC)
  microphoneManager = new MicrophoneManager();
  audioPlayer = new AudioPlayer();

  // Register API proxy IPC handlers
  setupApiProxyHandlers();

  createWindow();

  // Register global shortcuts
  globalShortcut.register('CommandOrControl+`', () => {
    if (mainWindow) {
      mainWindow.webContents.send('toggle-recording');
    }
  });

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

app.on('will-quit', () => {
  // Unregister all shortcuts
  globalShortcut.unregisterAll();

  // Cleanup audio managers
  if (microphoneManager) {
    microphoneManager.cleanup();
  }
  if (audioPlayer) {
    audioPlayer.cleanup();
  }

  // Close debug log
  closeDebugLog();
});

// ============================================
// API Proxy IPC Handlers (I-01 fix)
// Routes renderer HTTP calls through main process
// ============================================
function setupApiProxyHandlers() {
  const API_GATEWAY_URL = process.env.VITE_API_GATEWAY_URL || 'http://localhost:8000';

  // Generic API request proxy: renderer → main → Docker service
  ipcMain.handle('api:request', async (_event, method: string, urlPath: string, data?: any, headers?: Record<string, string>) => {
    const fullUrl = `${API_GATEWAY_URL}${urlPath}`;
    debugLog(`🌐 API Proxy: ${method} ${fullUrl}`);

    return new Promise((resolve) => {
      const url = new URL(fullUrl);
      const isHttps = url.protocol === 'https:';
      const transport = isHttps ? https : http;

      const options: http.RequestOptions = {
        hostname: url.hostname,
        port: url.port || (isHttps ? 443 : 80),
        path: url.pathname + url.search,
        method: method.toUpperCase(),
        headers: {
          'Content-Type': 'application/json',
          ...headers,
        },
        timeout: 30000,
      };

      const req = transport.request(options, (res) => {
        let body = '';
        res.on('data', (chunk: Buffer) => { body += chunk.toString(); });
        res.on('end', () => {
          debugLog(`✅ API Proxy response: ${res.statusCode} (${body.length} bytes)`);
          try {
            const parsed = JSON.parse(body);
            resolve({ status: res.statusCode, data: parsed, ok: (res.statusCode || 500) < 400 });
          } catch {
            resolve({ status: res.statusCode, data: body, ok: (res.statusCode || 500) < 400 });
          }
        });
      });

      req.on('error', (error: Error) => {
        debugLog(`❌ API Proxy error: ${error.message}`);
        resolve({ status: 0, data: null, error: error.message, ok: false });
      });

      req.on('timeout', () => {
        debugLog(`⏱️ API Proxy timeout`);
        req.destroy();
        resolve({ status: 0, data: null, error: 'Request timed out', ok: false });
      });

      if (data && ['POST', 'PUT', 'PATCH'].includes(method.toUpperCase())) {
        const payload = JSON.stringify(data);
        req.setHeader('Content-Length', Buffer.byteLength(payload));
        req.write(payload);
      }

      req.end();
    });
  });

  // Multipart form upload proxy (for audio files)
  ipcMain.handle('api:upload', async (_event, urlPath: string, fileBuffer: ArrayBuffer, filename: string, additionalFields?: Record<string, string>) => {
    const fullUrl = `${API_GATEWAY_URL}${urlPath}`;
    debugLog(`📤 API Upload: ${fullUrl} (${fileBuffer.byteLength} bytes)`);

    return new Promise((resolve) => {
      const boundary = '----FormBoundary' + Math.random().toString(36).substring(2);
      const url = new URL(fullUrl);
      const isHttps = url.protocol === 'https:';
      const transport = isHttps ? https : http;

      // Build multipart body
      const parts: Buffer[] = [];

      // Add file part
      parts.push(Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="audio"; filename="${filename}"\r\nContent-Type: application/octet-stream\r\n\r\n`));
      parts.push(Buffer.from(fileBuffer));
      parts.push(Buffer.from('\r\n'));

      // Add additional fields
      if (additionalFields) {
        for (const [key, value] of Object.entries(additionalFields)) {
          parts.push(Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="${key}"\r\n\r\n${value}\r\n`));
        }
      }

      parts.push(Buffer.from(`--${boundary}--\r\n`));
      const body = Buffer.concat(parts);

      const options: http.RequestOptions = {
        hostname: url.hostname,
        port: url.port || (isHttps ? 443 : 80),
        path: url.pathname + url.search,
        method: 'POST',
        headers: {
          'Content-Type': `multipart/form-data; boundary=${boundary}`,
          'Content-Length': body.length,
        },
        timeout: 30000,
      };

      const req = transport.request(options, (res) => {
        let respBody = '';
        res.on('data', (chunk: Buffer) => { respBody += chunk.toString(); });
        res.on('end', () => {
          try {
            const parsed = JSON.parse(respBody);
            resolve({ status: res.statusCode, data: parsed, ok: (res.statusCode || 500) < 400 });
          } catch {
            resolve({ status: res.statusCode, data: respBody, ok: (res.statusCode || 500) < 400 });
          }
        });
      });

      req.on('error', (error: Error) => {
        resolve({ status: 0, data: null, error: error.message, ok: false });
      });

      req.write(body);
      req.end();
    });
  });

  // Health check proxy for all services
  ipcMain.handle('api:health', async () => {
    const fullUrl = `${API_GATEWAY_URL}/health`;
    debugLog(`🏥 Health check: ${fullUrl}`);

    return new Promise((resolve) => {
      const url = new URL(fullUrl);
      const transport = url.protocol === 'https:' ? https : http;

      const req = transport.get(fullUrl, { timeout: 5000 }, (res) => {
        let body = '';
        res.on('data', (chunk: Buffer) => { body += chunk.toString(); });
        res.on('end', () => {
          try {
            resolve({ status: res.statusCode, data: JSON.parse(body), ok: res.statusCode === 200 });
          } catch {
            resolve({ status: res.statusCode, data: body, ok: res.statusCode === 200 });
          }
        });
      });

      req.on('error', (error: Error) => {
        resolve({ status: 0, data: null, error: error.message, ok: false });
      });

      req.on('timeout', () => {
        req.destroy();
        resolve({ status: 0, data: null, error: 'Health check timed out', ok: false });
      });
    });
  });

  debugLog('✅ API proxy IPC handlers registered');
}

// IPC handlers
ipcMain.handle('get-app-version', () => {
  return app.getVersion();
});

ipcMain.handle('minimize-window', () => {
  mainWindow?.minimize();
});

ipcMain.handle('maximize-window', () => {
  if (mainWindow?.isMaximized()) {
    mainWindow.unmaximize();
  } else {
    mainWindow?.maximize();
  }
});

ipcMain.handle('close-window', () => {
  mainWindow?.close();
});

