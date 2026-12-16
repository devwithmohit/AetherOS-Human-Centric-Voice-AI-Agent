// Global type declarations for the renderer process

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

export { };
