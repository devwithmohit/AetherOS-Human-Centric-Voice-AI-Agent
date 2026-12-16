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

  // YouTube automation
  youtube: {
    open: (params: { url: string; metadata?: any }) => {
      console.log('🔵 PRELOAD: youtube.open() called with:', {
        url: params.url?.substring(0, 60),
        hasMetadata: !!params.metadata,
        metadataType: params.metadata?.type,
        stepsCount: params.metadata?.steps?.length,
      });
      return ipcRenderer.invoke('youtube:open', params);
    },
    close: () => ipcRenderer.invoke('youtube:close'),
    getState: () => ipcRenderer.invoke('youtube:get-state'),
    onProgress: (callback: (data: { action: string; message: string }) => void) => {
      ipcRenderer.on('youtube:progress', (_event, data) => callback(data));
    },
    onComplete: (callback: (data: { message: string }) => void) => {
      ipcRenderer.on('youtube:complete', (_event, data) => callback(data));
    },
    onError: (callback: (data: { action: string; error: string }) => void) => {
      ipcRenderer.on('youtube:error', (_event, data) => callback(data));
    },
    onWindowClosed: (callback: () => void) => {
      ipcRenderer.on('youtube:window-closed', callback);
    },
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

// TypeScript declaration for window.electron
declare global {
  interface Window {
    electron: {
      getVersion: () => Promise<string>;
      minimizeWindow: () => Promise<void>;
      maximizeWindow: () => Promise<void>;
      closeWindow: () => Promise<void>;
      shell: {
        openExternal: (url: string) => Promise<void>;
      };
      youtube: {
        open: (params: { url: string; metadata?: any }) => Promise<{ success: boolean; windowId?: number; error?: string }>;
        close: () => Promise<{ success: boolean }>;
        getState: () => Promise<{ isOpen: boolean }>;
        onProgress: (callback: (data: { action: string; message: string }) => void) => void;
        onComplete: (callback: (data: { message: string }) => void) => void;
        onError: (callback: (data: { action: string; error: string }) => void) => void;
        onWindowClosed: (callback: () => void) => void;
      };
      onToggleRecording: (callback: () => void) => void;
      microphoneStart: () => Promise<{ success: boolean; error?: string }>;
      microphoneStop: () => Promise<{ success: boolean; error?: string }>;
      microphoneGetState: () => Promise<{ isRecording: boolean }>;
      microphoneGetDevices: () => Promise<{ success: boolean; devices: any[]; error?: string }>;
      audioPlay: (path: string) => Promise<{ success: boolean; method?: string; path?: string; error?: string }>;
      audioPause: () => Promise<{ success: boolean; error?: string }>;
      audioStop: () => Promise<{ success: boolean; error?: string }>;
      audioGetState: () => Promise<{ isPlaying: boolean; currentAudio: string | null }>;
      audioSetVolume: (volume: number) => Promise<{ success: boolean; volume?: number; error?: string }>;
      api: {
        request: (method: string, path: string, data?: any, headers?: Record<string, string>) =>
          Promise<{ status: number; data: any; ok: boolean; error?: string }>;
        upload: (path: string, fileBuffer: ArrayBuffer, filename: string, additionalFields?: Record<string, string>) =>
          Promise<{ status: number; data: any; ok: boolean; error?: string }>;
        health: () => Promise<{ status: number; data: any; ok: boolean; error?: string }>;
      };
      removeAllListeners: (channel: string) => void;
    };
  }
}
