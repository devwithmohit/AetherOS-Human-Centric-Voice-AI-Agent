/**
 * TypeScript interfaces and types for AetherOS Desktop Client
 */

// ============================================
// WebSocket Types
// ============================================

export type WebSocketMessageType =
  | 'connection'
  | 'transcription'
  | 'response'
  | 'status'
  | 'tool_call'
  | 'tool_result'
  | 'audio_chunk'
  | 'error'
  | 'ping'
  | 'pong'
  | 'message'
  | 'voice_input'
  | 'text_input';

export interface WebSocketMessage {
  type: WebSocketMessageType;
  data?: any;
  text?: string;
  audioUrl?: string;
  status?: string;
  tool?: string;
  result?: string;
  error?: string;
  timestamp?: string;
  execute?: {
    url: string;
    [key: string]: any;
  };
  action?: string;
  metadata?: AutomationMetadata;
}

export interface AutomationMetadata {
  type?: 'multi_step' | 'single_step';
  topic?: string;
  steps?: AutomationStep[];
  [key: string]: any;
}

export interface AutomationStep {
  action: 'open_tab' | 'wait_for_selector' | 'click' | 'type' | 'scroll';
  selector?: string;
  url?: string;
  delay?: number;
  message?: string;
  optional?: boolean;
  text?: string;
}

// ============================================
// App State Types
// ============================================

export type AppStatus = 'idle' | 'listening' | 'processing' | 'speaking';

export type InputMode = 'voice' | 'text';

export type LLMMode = 'local' | 'cloud' | 'hybrid';

export type Theme = 'light' | 'dark' | 'auto';

export type MemoryType = 'fact' | 'preference' | 'context' | 'conversation';

// ============================================
// Message Types
// ============================================

export interface Message {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp: Date;
  audioUrl?: string;
  toolStatus?: ToolStatus;
  isMarkdown?: boolean;
  metadata?: Record<string, any>;
}

export interface ToolStatus {
  tool: string;
  status: 'running' | 'complete' | 'error';
  result?: string;
  error?: string;
}

// ============================================
// Memory Types
// ============================================

export interface Memory {
  id: string;
  type: MemoryType;
  content: string;
  timestamp: Date;
  source?: string;
  metadata?: Record<string, any>;
}

export interface MemoryQuery {
  query: string;
  limit?: number;
  type?: MemoryType;
}

// ============================================
// Settings Types
// ============================================

export interface AppSettings {
  // Wake word & interaction
  wakeWord: string;
  pushToTalk: boolean;
  autoStart: boolean;

  // Appearance
  theme: Theme;

  // Voice
  voice: string;

  // Backend
  apiGatewayUrl: string;

  // Privacy
  enableLearning: boolean;
  dataRetentionDays: number;
  shareAnalytics: boolean;

  // Shortcuts
  recordingHotkey: string;

  // Models
  llmMode: LLMMode;
  llmModel: string;

  // Audio
  audioInputDevice?: string;
  audioOutputDevice?: string;
  micGain?: number;
  outputVolume?: number;
}

// ============================================
// API Response Types
// ============================================

export interface HealthCheckResponse {
  status: 'healthy' | 'degraded' | 'unhealthy';
  version?: string;
  services?: Record<string, ServiceHealth>;
}

export interface ServiceHealth {
  status: 'healthy' | 'degraded' | 'unhealthy';
  latency_ms?: number;
  error?: string;
}

export interface TranscriptionResponse {
  text?: string;
  transcript?: string;
  confidence?: number;
  language?: string;
  duration_ms?: number;
  error?: string;
}

export interface SynthesisResponse {
  audioUrl: string;
  duration?: number;
  error?: string;
}

export interface ChatResponse {
  response: string;
  audioUrl?: string;
  conversationId: string;
  toolCalls?: ToolCall[];
  error?: string;
}

export interface ToolCall {
  id: string;
  name: string;
  arguments: Record<string, any>;
  result?: any;
  error?: string;
}

// ============================================
// Audio Types
// ============================================

export interface AudioDevice {
  deviceId: string;
  label: string;
  kind: 'audioinput' | 'audiooutput';
  groupId: string;
}

export interface AudioRecordingOptions {
  sampleRate?: number;
  channelCount?: number;
  echoCancellation?: boolean;
  noiseSuppression?: boolean;
  autoGainControl?: boolean;
}

export interface AudioPlaybackOptions {
  volume?: number;
  autoplay?: boolean;
  loop?: boolean;
}

// ============================================
// Electron IPC Types
// ============================================

export interface ElectronAPI {
  // App info
  getVersion: () => Promise<string>;

  // Window controls
  minimizeWindow: () => Promise<void>;
  maximizeWindow: () => Promise<void>;
  closeWindow: () => Promise<void>;

  // Shell
  shell: {
    openExternal: (url: string) => Promise<void>;
  };

  // YouTube automation
  youtube: {
    open: (params: { url: string; metadata?: AutomationMetadata }) => Promise<{
      success: boolean;
      windowId?: number;
      error?: string;
    }>;
    close: () => Promise<{ success: boolean }>;
    getState: () => Promise<{ isOpen: boolean }>;
    onProgress: (callback: (data: { action: string; message: string }) => void) => void;
    onComplete: (callback: (data: { message: string }) => void) => void;
    onError: (callback: (data: { action: string; error: string }) => void) => void;
    onWindowClosed: (callback: () => void) => void;
  };

  // Audio recording
  onToggleRecording: (callback: () => void) => void;
  microphoneStart: () => Promise<{ success: boolean; error?: string }>;
  microphoneStop: () => Promise<{ success: boolean; error?: string }>;
  microphoneGetState: () => Promise<{ isRecording: boolean }>;
  microphoneGetDevices: () => Promise<{ success: boolean; devices: any[]; error?: string }>;

  // Audio playback
  audioPlay: (path: string) => Promise<{
    success: boolean;
    method?: string;
    path?: string;
    error?: string;
  }>;
  audioPause: () => Promise<{ success: boolean; error?: string }>;
  audioStop: () => Promise<{ success: boolean; error?: string }>;
  audioGetState: () => Promise<{ isPlaying: boolean; currentAudio: string | null }>;
  audioSetVolume: (volume: number) => Promise<{ success: boolean; volume?: number; error?: string }>;

  // Event cleanup
  removeAllListeners: (channel: string) => void;
}

// ============================================
// Utility Types
// ============================================

export interface APIError {
  message: string;
  code?: string;
  statusCode?: number;
  details?: any;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  pageSize: number;
  hasNext: boolean;
}

// ============================================
// Note: Window.electron interface is declared in src/global.d.ts
// ============================================
