import { contextBridge, ipcRenderer, shell } from 'electron';

// Expose protected methods that allow the renderer process to use
// the ipcRenderer without exposing the entire object
contextBridge.exposeInMainWorld('electron', {
  // App info
  getVersion: () => ipcRenderer.invoke('get-app-version'),

  // Window controls
  minimizeWindow: () => ipcRenderer.invoke('minimize-window'),
  maximizeWindow: () => ipcRenderer.invoke('maximize-window'),
  closeWindow: () => ipcRenderer.invoke('close-window'),

  // Shell (for opening URLs in browser)
  shell: {
    openExternal: (url: string) => shell.openExternal(url),
  },

  // Audio recording events
  onToggleRecording: (callback: () => void) => {
    ipcRenderer.on('toggle-recording', callback);
  },

  // Microphone
  microphoneStart: () => ipcRenderer.invoke('microphone:start'),
  microphoneStop: () => ipcRenderer.invoke('microphone:stop'),
  microphoneGetState: () => ipcRenderer.invoke('microphone:get-state'),
  microphoneGetDevices: () => ipcRenderer.invoke('microphone:get-devices'),

  // Audio player
  audioPlay: (path: string) => ipcRenderer.invoke('audio:play', path),
  audioPause: () => ipcRenderer.invoke('audio:pause'),
  audioStop: () => ipcRenderer.invoke('audio:stop'),
  audioGetState: () => ipcRenderer.invoke('audio:get-state'),
  audioSetVolume: (volume: number) => ipcRenderer.invoke('audio:set-volume', volume),

  // API proxy (routes HTTP calls through main process to avoid CSP issues)
  api: {
    request: (method: string, path: string, data?: any, headers?: Record<string, string>) =>
      ipcRenderer.invoke('api:request', method, path, data, headers),
    upload: (path: string, fileBuffer: ArrayBuffer, filename: string, additionalFields?: Record<string, string>) =>
      ipcRenderer.invoke('api:upload', path, fileBuffer, filename, additionalFields),
    health: () => ipcRenderer.invoke('api:health'),
  },

  // Remove listeners
  removeAllListeners: (channel: string) => {
    ipcRenderer.removeAllListeners(channel);
  },
});
