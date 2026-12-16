import { useAppStore } from '@store/appStore';
import { audioService } from '@services/audio';

export type WebSocketMessageType =
  | 'connection'
  | 'transcription'
  | 'assistant_message'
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
  | 'text_input'
  | 'approve'
  | 'reject';

export interface WebSocketMessage {
  type: WebSocketMessageType;
  data?: any;
  text?: string;
  audio_base64?: string | null;
  audioUrl?: string;
  requires_approval?: boolean;
  action_id?: string | null;
  action_type?: string | null;
  risk_level?: string | null;
  clarification_needed?: boolean;
  blocked?: boolean;
  executed?: boolean;
  status?: string;
  tool?: string;
  result?: string;
  error?: string;
  timestamp?: string;
  voice_reply?: boolean;
  voice?: string;
}

class WebSocketService {
  private ws: WebSocket | null = null;
  private reconnectTimeout: NodeJS.Timeout | null = null;
  private reconnectAttempts = 0;
  private maxReconnectAttempts = 5;
  private reconnectDelay = 3000;
  private isIntentionallyClosed = false;
  private pingInterval: NodeJS.Timeout | null = null;
  private messageHandlers: Map<WebSocketMessageType, Set<(data: any) => void>> = new Map();

  constructor() {
    this.initializeHandlers();
  }

  private initializeHandlers() {
    const types: WebSocketMessageType[] = [
      'connection',
      'transcription',
      'assistant_message',
      'response',
      'status',
      'tool_call',
      'tool_result',
      'audio_chunk',
      'error',
      'ping',
      'pong',
    ];
    types.forEach((type) => this.messageHandlers.set(type, new Set()));
  }

  connect(url?: string): Promise<void> {
    return new Promise((resolve, reject) => {
      const wsUrl = url || this.getWebSocketUrl();

      try {
        this.ws = new WebSocket(wsUrl);

        this.ws.onopen = () => {
          this.reconnectAttempts = 0;
          this.isIntentionallyClosed = false;
          useAppStore.getState().setConnected(true);
          this.startHeartbeat();
          resolve();
        };

        this.ws.onmessage = (event) => {
          this.handleMessage(event.data);
        };

        this.ws.onerror = () => {
          useAppStore.getState().setConnected(false);
        };

        this.ws.onclose = (event) => {
          useAppStore.getState().setConnected(false);
          this.stopHeartbeat();
          if (!this.isIntentionallyClosed && event.code !== 1000) {
            this.attemptReconnect();
          }
        };
      } catch (error) {
        reject(error);
      }
    });
  }

  private getWebSocketUrl(): string {
    const { wsUrl, gatewayUrl } = useAppStore.getState().settings;
    if (wsUrl && (wsUrl.startsWith('ws://') || wsUrl.startsWith('wss://'))) {
      return wsUrl;
    }
    return gatewayUrl.replace(/^http/, 'ws') + '/ws';
  }

  private handleMessage(data: string) {
    try {
      const message: WebSocketMessage = JSON.parse(data);

      if (message.type === 'ping') {
        this.send({ type: 'pong' });
        return;
      }

      const handlers = this.messageHandlers.get(message.type);
      if (handlers) {
        handlers.forEach((handler) => handler(message.data || message));
      }

      this.handleBuiltInMessages(message);
    } catch (error) {
      console.error('Failed to parse WebSocket message:', error);
    }
  }

  private handleBuiltInMessages(message: WebSocketMessage) {
    const store = useAppStore.getState();

    switch (message.type) {
      case 'connection':
        break;

      case 'transcription':
        if (message.text) {
          store.addMessage({
            role: 'user',
            content: message.text,
          });
        }
        break;

      case 'assistant_message':
      case 'response': {
        store.setTyping(false);

        if (
          message.action_id &&
          (message.status === 'APPROVED' ||
            message.status === 'REJECTED' ||
            message.status === 'EXECUTED' ||
            message.status === 'FAILED')
        ) {
          store.updateApprovalStatus(message.action_id, message.status);
        }

        if (message.text) {
          store.addMessage({
            role: 'assistant',
            content: message.text,
            audioUrl: message.audioUrl,
            clarificationNeeded: Boolean(message.clarification_needed),
            blocked: Boolean(message.blocked),
            approval:
              message.requires_approval && message.action_id
                ? {
                    actionId: message.action_id,
                    actionType: message.action_type || 'ACTION',
                    riskLevel: message.risk_level || 'high',
                    status: 'PENDING',
                  }
                : undefined,
            isMarkdown: true,
          });
        }

        if (message.audio_base64 && store.settings.voiceReplyEnabled) {
          audioService.enqueueBase64Mp3(message.audio_base64);
        }
        break;
      }

      case 'status':
        if (message.status === 'processing') {
          store.setStatus('processing');
          store.setTyping(true);
        } else if (message.status === 'speaking') {
          store.setStatus('speaking');
        } else if (message.status === 'complete') {
          store.setStatus('idle');
          store.setTyping(false);
        }
        break;

      case 'error':
        store.setStatus('idle');
        store.setTyping(false);
        store.addMessage({
          role: 'system',
          content: `Error: ${message.error || 'Unknown error'}`,
        });
        break;

      default:
        break;
    }
  }

  private attemptReconnect() {
    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      return;
    }
    this.reconnectAttempts++;
    const delay = this.reconnectDelay * Math.min(this.reconnectAttempts, 3);
    this.reconnectTimeout = setTimeout(() => {
      this.connect().catch(() => {});
    }, delay);
  }

  private startHeartbeat() {
    this.stopHeartbeat();
    this.pingInterval = setInterval(() => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.send({ type: 'ping' });
      }
    }, 30000);
  }

  private stopHeartbeat() {
    if (this.pingInterval) {
      clearInterval(this.pingInterval);
      this.pingInterval = null;
    }
  }

  send(message: WebSocketMessage) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
    } else {
      console.warn('WebSocket is not connected');
    }
  }

  on(type: WebSocketMessageType, handler: (data: any) => void): () => void {
    const handlers = this.messageHandlers.get(type);
    if (handlers) {
      handlers.add(handler);
    }
    return () => {
      const currentHandlers = this.messageHandlers.get(type);
      if (currentHandlers) {
        currentHandlers.delete(handler);
      }
    };
  }

  disconnect() {
    this.isIntentionallyClosed = true;
    this.stopHeartbeat();
    if (this.reconnectTimeout) {
      clearTimeout(this.reconnectTimeout);
      this.reconnectTimeout = null;
    }
    if (this.ws) {
      this.ws.close(1000, 'Intentional disconnect');
      this.ws = null;
    }
    useAppStore.getState().setConnected(false);
  }

  reconnect(): Promise<void> {
    this.disconnect();
    this.reconnectAttempts = 0;
    this.isIntentionallyClosed = false;
    return this.connect();
  }

  isConnected(): boolean {
    return this.ws !== null && this.ws.readyState === WebSocket.OPEN;
  }
}

export const wsService = new WebSocketService();
