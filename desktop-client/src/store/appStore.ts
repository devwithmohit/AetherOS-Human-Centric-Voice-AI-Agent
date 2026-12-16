import { create } from 'zustand';

export type AppStatus = 'idle' | 'listening' | 'processing' | 'speaking';

export interface ActionApproval {
  actionId: string;
  actionType: string;
  riskLevel?: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'EXECUTED' | 'FAILED';
}

export interface Message {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp: Date;
  audioUrl?: string;
  approval?: ActionApproval;
  clarificationNeeded?: boolean;
  blocked?: boolean;
  toolStatus?: {
    tool: string;
    status: 'running' | 'complete' | 'error';
    result?: string;
  };
  isMarkdown?: boolean;
}

export interface PersistedSettings {
  gatewayUrl: string;
  wsUrl: string;
  apiGatewayUrl: string;
  voiceReplyEnabled: boolean;
  ttsVoice: string;
  voice: string;
  theme: 'light' | 'dark' | 'auto';
  pushToTalk: boolean;
  autoStart: boolean;
  recordingHotkey: string;
  llmMode: 'local' | 'cloud' | 'hybrid';
  llmModel: string;
  shareAnalytics: boolean;
}

const SETTINGS_STORAGE_KEY = 'aetheros_settings_v2';

const DEFAULT_SETTINGS: PersistedSettings = {
  gatewayUrl: 'http://127.0.0.1:8000',
  wsUrl: 'ws://127.0.0.1:8000/ws',
  apiGatewayUrl: 'http://127.0.0.1:8000',
  voiceReplyEnabled: true,
  ttsVoice: 'en-IN-NeerjaNeural',
  voice: 'en-IN-NeerjaNeural',
  theme: 'dark',
  pushToTalk: false,
  autoStart: true,
  recordingHotkey: 'CommandOrControl+`',
  llmMode: 'cloud',
  llmModel: 'gemini-2.5-flash',
  shareAnalytics: false,
};

function loadPersistedSettings(): PersistedSettings {
  if (typeof window === 'undefined' || !window.localStorage) {
    return DEFAULT_SETTINGS;
  }
  try {
    const raw = window.localStorage.getItem(SETTINGS_STORAGE_KEY);
    if (!raw) return DEFAULT_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<PersistedSettings>;
    const merged: PersistedSettings = { ...DEFAULT_SETTINGS, ...parsed };
    merged.apiGatewayUrl = merged.gatewayUrl;
    merged.voice = merged.ttsVoice;
    return merged;
  } catch {
    return DEFAULT_SETTINGS;
  }
}

function savePersistedSettings(settings: PersistedSettings): void {
  if (typeof window === 'undefined' || !window.localStorage) return;
  try {
    window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // Ignore storage quota errors
  }
}

interface AppState {
  // Status
  status: AppStatus;
  setStatus: (status: AppStatus) => void;
  isSpeaking: boolean;
  setSpeaking: (isSpeaking: boolean) => void;

  // Audio levels
  micLevel: number;
  setMicLevel: (level: number) => void;

  // Chat
  messages: Message[];
  addMessage: (message: Omit<Message, 'id' | 'timestamp'>) => void;
  updateApprovalStatus: (
    actionId: string,
    status: 'APPROVED' | 'REJECTED' | 'EXECUTED' | 'FAILED'
  ) => void;
  clearMessages: () => void;
  isTyping: boolean;
  setTyping: (isTyping: boolean) => void;
  inputMode: 'voice' | 'text';
  setInputMode: (mode: 'voice' | 'text') => void;

  // Settings
  settings: PersistedSettings;
  updateSettings: (settings: Partial<PersistedSettings>) => void;
  resetSettings: () => void;

  // WebSocket connection
  isConnected: boolean;
  setConnected: (connected: boolean) => void;
}

export const useAppStore = create<AppState>((set) => ({
  status: 'idle',
  setStatus: (status) => set({ status }),
  isSpeaking: false,
  setSpeaking: (isSpeaking) =>
    set((state) => ({
      isSpeaking,
      status: isSpeaking ? 'speaking' : state.status === 'speaking' ? 'idle' : state.status,
    })),

  micLevel: 0,
  setMicLevel: (micLevel) => set({ micLevel }),

  messages: [],
  addMessage: (message) =>
    set((state) => ({
      messages: [
        ...state.messages,
        {
          ...message,
          id: crypto.randomUUID(),
          timestamp: new Date(),
        },
      ],
    })),
  updateApprovalStatus: (actionId, status) =>
    set((state) => ({
      messages: state.messages.map((msg) =>
        msg.approval?.actionId === actionId
          ? { ...msg, approval: { ...msg.approval, status } }
          : msg
      ),
    })),
  clearMessages: () => set({ messages: [] }),
  isTyping: false,
  setTyping: (isTyping) => set({ isTyping }),
  inputMode: 'voice',
  setInputMode: (inputMode) => set({ inputMode }),

  settings: loadPersistedSettings(),
  updateSettings: (partial) =>
    set((state) => {
      const next: PersistedSettings = {
        ...state.settings,
        ...partial,
      };
      if (partial.gatewayUrl !== undefined) {
        next.apiGatewayUrl = partial.gatewayUrl;
      } else if (partial.apiGatewayUrl !== undefined) {
        next.gatewayUrl = partial.apiGatewayUrl;
      }
      if (partial.ttsVoice !== undefined) {
        next.voice = partial.ttsVoice;
      } else if (partial.voice !== undefined) {
        next.ttsVoice = partial.voice;
      }
      savePersistedSettings(next);
      return { settings: next };
    }),
  resetSettings: () => {
    savePersistedSettings(DEFAULT_SETTINGS);
    set({ settings: DEFAULT_SETTINGS });
  },

  isConnected: false,
  setConnected: (isConnected) => set({ isConnected }),
}));
