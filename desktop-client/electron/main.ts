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
let youtubeBrowserWindow: BrowserWindow | null = null;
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

// YouTube BrowserWindow IPC Handlers
ipcMain.handle('youtube:open', async (event, { url, metadata }) => {
  debugLog('\n🎬 ===== YOUTUBE AUTOMATION REQUEST =====');
  debugLog('   URL:', url);
  debugLog('   Metadata type:', metadata?.type);
  debugLog('   Steps count:', metadata?.steps?.length || 0);
  if (metadata?.steps) {
    debugLog('   Steps:', metadata.steps.map((s: any) => s.action).join(' → '));
  }
  debugLog('==========================================\n');

  try {
    if (!youtubeBrowserWindow || youtubeBrowserWindow.isDestroyed()) {
      debugLog('📺 Creating new YouTube BrowserWindow...');
      youtubeBrowserWindow = new BrowserWindow({
        width: 1280,
        height: 720,
        parent: mainWindow || undefined,
        webPreferences: {
          nodeIntegration: false,
          contextIsolation: true,
          webSecurity: true,
        },
        title: 'YouTube - AetherOS',
        backgroundColor: '#0f172a',
      });

      // Open DevTools for debugging
      if (process.env.NODE_ENV === 'development') {
        youtubeBrowserWindow.webContents.openDevTools();
      }

      youtubeBrowserWindow.on('closed', () => {
        debugLog('📺 YouTube window closed');
        youtubeBrowserWindow = null;
        // Notify renderer that window closed
        mainWindow?.webContents.send('youtube:window-closed');
      });
    } else {
      debugLog('📺 Reusing existing YouTube BrowserWindow');
    }

    // Load the URL
    debugLog('📂 Loading URL:', url);
    await youtubeBrowserWindow.loadURL(url);
    youtubeBrowserWindow.show();
    debugLog('✅ Window ready and visible');

    // Execute automation steps if provided
    if (metadata?.type === 'multi_step' && metadata.steps) {
      debugLog('🤖 Starting automation sequence...');
      await executeYouTubeAutomation(youtubeBrowserWindow, metadata.steps);
    } else {
      debugLog('ℹ️  No automation steps provided');
    }

    debugLog('✅ YouTube automation request completed successfully');
    return { success: true, windowId: youtubeBrowserWindow.id };
  } catch (error: any) {
    debugLog('\n❌ ===== YOUTUBE AUTOMATION FAILED =====');
    debugLog('   Error:', error.message);
    debugLog('   Stack:', error.stack);
    debugLog('==========================================\n');
    return { success: false, error: error.message };
  }
});

ipcMain.handle('youtube:close', () => {
  if (youtubeBrowserWindow && !youtubeBrowserWindow.isDestroyed()) {
    youtubeBrowserWindow.close();
    youtubeBrowserWindow = null;
  }
  return { success: true };
});

ipcMain.handle('youtube:get-state', () => {
  return {
    isOpen: youtubeBrowserWindow !== null && !youtubeBrowserWindow?.isDestroyed(),
  };
});

// Helper function to log page state for debugging
async function logPageState(window: BrowserWindow, context: string) {
  try {
    const pageInfo = await window.webContents.executeJavaScript(`
      (function() {
        return {
          url: window.location.href,
          title: document.title,
          readyState: document.readyState,
          videoRenderers: document.querySelectorAll('ytd-video-renderer').length,
          thumbnailLinks: document.querySelectorAll('a#thumbnail').length,
          videoPlayer: !!document.querySelector('.html5-video-player'),
          playButtons: document.querySelectorAll('button.ytp-large-play-button, .ytp-play-button').length,
        };
      })()
    `);
    debugLog(`\n🔍 [${context}] Page State:`, JSON.stringify(pageInfo, null, 2));
    return pageInfo;
  } catch (error) {
    debugLog(`❌ Failed to get page state:`, error);
    return null;
  }
}

// Helper function to test if selector exists on page
async function testSelector(window: BrowserWindow, selector: string): Promise<boolean> {
  try {
    const exists = await window.webContents.executeJavaScript(`
      !!document.querySelector('${selector}')
    `);
    debugLog(`🎯 Selector test: "${selector}" -> ${exists ? '✅ FOUND' : '❌ NOT FOUND'}`);
    return exists;
  } catch (error) {
    debugLog(`❌ Error testing selector "${selector}":`, error);
    return false;
  }
}

// YouTube automation helper function
async function executeYouTubeAutomation(
  window: BrowserWindow,
  steps: Array<{
    action: string;
    selector?: string;
    url?: string;
    delay?: number;
    message?: string;
    optional?: boolean;
  }>
) {
  debugLog('\n🎬 Starting YouTube Automation');
  debugLog(`📋 Total steps: ${steps.length}`);

  for (let i = 0; i < steps.length; i++) {
    const step = steps[i];
    debugLog(`\n▶️ Step ${i + 1}/${steps.length}: ${step.action}`);
    debugLog(`   Selector: ${step.selector || 'N/A'}`);
    debugLog(`   URL: ${step.url?.substring(0, 60) || 'N/A'}...`);
    debugLog(`   Optional: ${step.optional ? 'YES' : 'NO'}`);

    try {
      // Send progress update with custom message or default
      const progressMessage = step.message || getProgressMessage(step.action);
      mainWindow?.webContents.send('youtube:progress', {
        action: step.action,
        message: progressMessage,
      });

      switch (step.action) {
        case 'open_tab':
          if (step.url) {
            debugLog(`   📂 Loading URL: ${step.url}`);
            await window.loadURL(step.url);
            debugLog(`   ⏳ Waiting for page load...`);
            await waitForPageLoad(window);
            debugLog(`   ✅ Page loaded!`);
            await logPageState(window, 'After open_tab');
            // Extra wait for dynamic content
            await new Promise(resolve => setTimeout(resolve, 1000));
          }
          break;

        case 'wait_for_selector':
          if (step.selector) {
            debugLog(`   🔍 Waiting for selector: ${step.selector}`);
            const timeout = step.delay || 5000;
            await logPageState(window, 'Before wait_for_selector');
            const found = await waitForSelector(window, step.selector, timeout);
            debugLog(`   ✅ Selector found: ${found}`);
            await logPageState(window, 'After wait_for_selector');
            // Additional delay after selector found
            if (step.delay) {
              debugLog(`   ⏱️  Additional delay: ${step.delay}ms`);
              await new Promise(resolve => setTimeout(resolve, step.delay));
            }
          }
          break;

        case 'click':
          if (step.selector) {
            debugLog(`   🖱️  Attempting click on: ${step.selector}`);
            await logPageState(window, 'Before click');

            // Support multiple selectors (comma-separated)
            const selectors = step.selector.split(',').map(s => s.trim());
            let clicked = false;

            for (const selector of selectors) {
              debugLog(`   🎯 Trying selector: ${selector}`);

              // Test if selector exists first
              const exists = await testSelector(window, selector);
              if (!exists) {
                debugLog(`   ⚠️  Selector not found, skipping: ${selector}`);
                continue;
              }

              // Try clicking with improved visibility and clickability checks
              try {
                debugLog(`   🖱️  Executing click on: ${selector}`);

                // First wait a bit for any animations to complete
                await new Promise(resolve => setTimeout(resolve, 500));

                const result = await window.webContents.executeJavaScript(`
                  (function() {
                    try {
                      const element = document.querySelector('${selector}');
                      if (!element) {
                        console.error('Element not found for selector:', '${selector}');
                        return false;
                      }

                      console.log('Found element:', element.tagName, element.className);

                      // Check if element is actually visible and clickable
                      const rect = element.getBoundingClientRect();
                      const isVisible = rect.width > 0 && rect.height > 0 &&
                                        rect.top >= 0 && rect.left >= 0;
                      const hasOffsetParent = element.offsetParent !== null;

                      console.log('Element visibility:', { isVisible, hasOffsetParent, rect });

                      if (!isVisible || !hasOffsetParent) {
                        console.warn('Element not visible or not in layout');
                        // Try to make it visible
                        element.style.display = 'block';
                        element.style.visibility = 'visible';
                      }

                      // Scroll into view with more aggressive settings
                      element.scrollIntoView({
                        behavior: 'instant',
                        block: 'center',
                        inline: 'center'
                      });

                      // Wait for scroll to complete
                      return new Promise((resolve) => {
                        setTimeout(() => {
                          try {
                            // Try dispatchEvent first (more reliable for YouTube)
                            const mouseDownEvent = new MouseEvent('mousedown', {
                              bubbles: true,
                              cancelable: true,
                              view: window,
                              clientX: rect.left + rect.width / 2,
                              clientY: rect.top + rect.height / 2
                            });
                            element.dispatchEvent(mouseDownEvent);

                            const mouseUpEvent = new MouseEvent('mouseup', {
                              bubbles: true,
                              cancelable: true,
                              view: window,
                              clientX: rect.left + rect.width / 2,
                              clientY: rect.top + rect.height / 2
                            });
                            element.dispatchEvent(mouseUpEvent);

                            const clickEvent = new MouseEvent('click', {
                              bubbles: true,
                              cancelable: true,
                              view: window,
                              clientX: rect.left + rect.width / 2,
                              clientY: rect.top + rect.height / 2
                            });
                            element.dispatchEvent(clickEvent);

                            // Also try native click as fallback
                            element.click();

                            console.log('Click events dispatched successfully');
                            resolve(true);
                          } catch (error) {
                            console.error('Click error:', error.message);
                            resolve(false);
                          }
                        }, 300);
                      });
                    } catch (error) {
                      console.error('Click error:', error.message);
                      return false;
                    }
                  })()
                `);

                if (result) {
                  clicked = true;
                  debugLog(`   ✅ Successfully clicked: ${selector}`);
                  break;
                } else {
                  debugLog(`   ❌ Click returned false for: ${selector}`);
                }
              } catch (err: any) {
                console.error(`   ❌ Exception while clicking ${selector}:`, err.message);
              }
            }

            // If step is optional and click failed, just warn
            if (!clicked && step.optional) {
              debugLog(`   ℹ️  Optional step skipped (no click succeeded): ${step.selector}`);
            } else if (!clicked) {
              console.error(`   ❌ FAILED: Could not click any selector: ${step.selector}`);
              await logPageState(window, 'After failed click');
              throw new Error(`Could not find clickable element: ${step.selector}`);
            }

            // Wait after click for page to respond
            debugLog(`   ⏳ Waiting 2s for page response...`);
            await new Promise(resolve => setTimeout(resolve, 2000));
            await logPageState(window, 'After click');
          }
          break;
      }

      // Optional delay between steps
      if (step.delay && step.action !== 'wait_for_selector') {
        debugLog(`   ⏱️  Step delay: ${step.delay}ms`);
        await new Promise(resolve => setTimeout(resolve, step.delay));
      }

      debugLog(`   ✅ Step ${i + 1} completed!`);
    } catch (error: any) {
      console.error(`\n❌ ===== AUTOMATION STEP FAILED =====`);
      console.error(`   Step: ${i + 1}/${steps.length}`);
      console.error(`   Action: ${step.action}`);
      console.error(`   Selector: ${step.selector || 'N/A'}`);
      console.error(`   Error: ${error.message}`);
      console.error(`   Optional: ${step.optional ? 'YES' : 'NO'}`);
      console.error(`=====================================\n`);

      // If step is optional, continue to next step
      if (step.optional) {
        debugLog(`ℹ️  Optional step failed, continuing to next step...`);
        continue;
      }

      // Send error notification
      mainWindow?.webContents.send('youtube:error', {
        action: step.action,
        error: error.message,
      });

      // Don't break the whole flow for non-critical errors
      if (step.action === 'click') {
        debugLog(`⚠️  Click failed, but continuing automation...`);
        continue;
      }
    }
  }

  debugLog('\n🎉 YouTube Automation Complete!');

  // Send completion notification
  mainWindow?.webContents.send('youtube:complete', {
    message: '✅ Video is ready!',
  });
}

async function waitForPageLoad(window: BrowserWindow, timeout: number = 15000): Promise<void> {
  debugLog('   ⏳ Registering page load listener...');

  return new Promise((resolve, reject) => {
    let timeoutId: NodeJS.Timeout | null = null;

    const listener = () => {
      debugLog('   ✅ Page load event received!');
      if (timeoutId) clearTimeout(timeoutId);
      window.webContents.removeListener('did-finish-load', listener);
      resolve();
    };

    // Set timeout
    timeoutId = setTimeout(() => {
      debugLog(`   ⚠️ Page load timeout after ${timeout}ms`);
      window.webContents.removeListener('did-finish-load', listener);
      // Resolve anyway instead of rejecting, to let automation continue
      resolve();
    }, timeout);

    window.webContents.on('did-finish-load', listener);
    debugLog('   👂 Listening for did-finish-load event...');
  });
}

async function waitForSelector(
  window: BrowserWindow,
  selector: string,
  timeout: number = 5000
): Promise<boolean> {
  debugLog(`   ⏳ waitForSelector: "${selector}" (timeout: ${timeout}ms)`);
  const startTime = Date.now();
  let attempts = 0;

  while (Date.now() - startTime < timeout) {
    attempts++;
    try {
      const exists = await window.webContents.executeJavaScript(`
        !!document.querySelector('${selector}')
      `);
      if (exists) {
        debugLog(`   ✅ Found after ${attempts} attempts (${Date.now() - startTime}ms)`);
        return true;
      }
    } catch (error: any) {
      console.warn(`   ⚠️  Check attempt ${attempts} error:`, error.message);
    }
    await new Promise(resolve => setTimeout(resolve, 200));
  }

  console.error(`   ❌ Timeout after ${attempts} attempts (${timeout}ms)`);
  throw new Error(`Timeout waiting for selector: ${selector}`);
}

function getProgressMessage(action: string): string {
  switch (action) {
    case 'open_tab':
      return '🔍 Opening YouTube...';
    case 'wait_for_selector':
      return '⏳ Loading...';
    case 'click':
      return '▶️ Playing...';
    default:
      return '⚙️ Processing...';
  }
}
