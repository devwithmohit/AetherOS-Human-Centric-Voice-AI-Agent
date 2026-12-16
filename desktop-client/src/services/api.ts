import { useAppStore } from '@store/appStore';

/**
 * API Response type from IPC proxy
 */
interface ApiProxyResponse {
  status: number;
  data: any;
  ok: boolean;
  error?: string;
}

/**
 * Determines if we're running inside Electron with the IPC API proxy available.
 */
function isElectronWithProxy(): boolean {
  return typeof window !== 'undefined' && !!window.electron?.api;
}

/**
 * ApiClient routes all HTTP calls through the Electron main process IPC proxy
 * when running in Electron, or falls back to fetch for browser dev mode.
 *
 * This avoids CSP/CORS issues since the main process (Node.js) makes the actual
 * HTTP calls to Docker services, not the renderer process.
 */
class ApiClient {
  private getBaseURL(): string {
    return useAppStore.getState().settings.apiGatewayUrl;
  }

  /**
   * Core request method — routes through IPC proxy or falls back to fetch.
   */
  private async request(method: string, path: string, data?: any, headers?: Record<string, string>): Promise<any> {
    if (isElectronWithProxy()) {
      // Route through Electron main process IPC proxy
      const response: ApiProxyResponse = await window.electron.api.request(method, path, data, headers);

      if (!response.ok) {
        const errorMsg = response.error || response.data?.error || `Request failed with status ${response.status}`;
        console.error(`API Error [${method} ${path}]:`, errorMsg);
        throw new Error(errorMsg);
      }

      return response.data;
    } else {
      // Browser fallback — direct fetch (dev mode only)
      const baseURL = this.getBaseURL();
      const options: RequestInit = {
        method: method.toUpperCase(),
        headers: {
          'Content-Type': 'application/json',
          ...headers,
        },
      };

      if (data && ['POST', 'PUT', 'PATCH'].includes(method.toUpperCase())) {
        options.body = JSON.stringify(data);
      }

      const response = await fetch(`${baseURL}${path}`, options);

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new Error(errorData.error || `Request failed with status ${response.status}`);
      }

      return response.json();
    }
  }

  /**
   * Upload a file via multipart form data through IPC proxy.
   */
  private async upload(path: string, file: Blob, filename: string, additionalFields?: Record<string, string>): Promise<any> {
    if (isElectronWithProxy()) {
      // Convert Blob to ArrayBuffer for IPC transfer
      const buffer = await file.arrayBuffer();
      const response: ApiProxyResponse = await window.electron.api.upload(path, buffer, filename, additionalFields);

      if (!response.ok) {
        const errorMsg = response.error || response.data?.error || `Upload failed with status ${response.status}`;
        throw new Error(errorMsg);
      }

      return response.data;
    } else {
      // Browser fallback
      const baseURL = this.getBaseURL();
      const formData = new FormData();
      formData.append('file', file, filename);
      if (additionalFields) {
        for (const [key, value] of Object.entries(additionalFields)) {
          formData.append(key, value);
        }
      }

      const response = await fetch(`${baseURL}${path}`, {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        throw new Error(`Upload failed with status ${response.status}`);
      }

      return response.json();
    }
  }

  // ============================================
  // Health check
  // ============================================
  async healthCheck(): Promise<{ status: string; version?: string }> {
    if (isElectronWithProxy()) {
      const response = await window.electron.api.health();
      return response.data;
    }
    return this.request('GET', '/health');
  }

  // ============================================
  // Speech-to-Text (uses legacy route for backward compat)
  // ============================================
  async transcribeAudio(audioBlob: Blob): Promise<{
    text?: string;
    transcript?: string;
    confidence?: number;
    language?: string;
    duration_ms?: number;
  }> {
    return this.upload('/api/stt/transcribe', audioBlob, 'recording.webm');
  }

  // ============================================
  // Text-to-Speech (reads binary audio/mpeg stream into Object URL)
  // ============================================
  async synthesizeSpeech(text: string, voice?: string): Promise<{ audioUrl: string }> {
    const baseURL = this.getBaseURL();
    const response = await fetch(`${baseURL}/api/tts/synthesize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text,
        voice: voice || useAppStore.getState().settings.ttsVoice,
        format: 'mp3',
      }),
    });

    if (!response.ok) {
      throw new Error(`TTS synthesis failed with status ${response.status}`);
    }

    const blob = await response.blob();
    return { audioUrl: URL.createObjectURL(blob) };
  }

  // ============================================
  // Chat completion (via orchestrator WebSocket)
  // Note: Primary chat goes through WebSocket, this is the REST fallback
  // ============================================
  async sendMessage(message: string, conversationId?: string): Promise<{
    response: string;
    audioUrl?: string;
    conversationId: string;
    toolCalls?: any[];
  }> {
    return this.request('POST', '/api/v1/agent/chat', {
      message,
      conversationId,
      model: useAppStore.getState().settings.llmModel,
      mode: useAppStore.getState().settings.llmMode,
    });
  }

  // ============================================
  // Memory API (uses v1 prefix to match backend router)
  // ============================================
  async getMemories(userId?: string): Promise<any[]> {
    const params = userId ? `?userId=${userId}` : '';
    const data = await this.request('GET', `/api/v1/memory/list${params}`);
    return data.memories || [];
  }

  async deleteMemory(memoryId: string): Promise<void> {
    await this.request('DELETE', `/api/v1/memory/${memoryId}`);
  }

  async updateMemory(memoryId: string, content: string): Promise<void> {
    await this.request('PUT', `/api/v1/memory/${memoryId}`, { content });
  }

  async clearMemories(userId?: string): Promise<void> {
    await this.request('POST', '/api/v1/memory/clear', { userId });
  }

  async getRecentContext(limit: number = 10): Promise<any[]> {
    const data = await this.request('GET', `/api/v1/memory/recent?limit=${limit}`);
    return data.context || [];
  }

  // ============================================
  // Settings sync
  // ============================================
  async syncSettings(settings: any): Promise<void> {
    await this.request('POST', '/api/v1/agent/settings/sync', settings);
  }

  async getSettings(): Promise<any> {
    return this.request('GET', '/api/v1/agent/settings');
  }

  // ============================================
  // Tool execution
  // ============================================
  async executeToolCall(toolName: string, parameters: any): Promise<any> {
    return this.request('POST', '/api/v1/executor/execute', {
      tool: toolName,
      parameters,
    });
  }

  // ============================================
  // Analytics (if enabled)
  // ============================================
  async sendAnalytics(event: string, data: any): Promise<void> {
    const { shareAnalytics } = useAppStore.getState().settings;

    if (!shareAnalytics) {
      return;
    }

    try {
      await this.request('POST', '/api/v1/agent/analytics/event', {
        event,
        data,
        timestamp: new Date().toISOString(),
      });
    } catch (error) {
      // Silently fail analytics
      console.warn('Analytics failed:', error);
    }
  }
}

export const apiClient = new ApiClient();
