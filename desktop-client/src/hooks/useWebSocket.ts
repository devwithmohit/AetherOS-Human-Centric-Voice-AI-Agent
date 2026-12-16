import { useEffect } from 'react';
import { useAppStore } from '@store/appStore';
import { wsService } from '@services/websocket';

export const useWebSocket = (url?: string) => {
  const isConnected = useAppStore((state) => state.isConnected);

  useEffect(() => {
    let active = true;

    wsService.connect(url).catch((error) => {
      if (active) {
        console.error('Failed to connect to WebSocket:', error);
      }
    });

    return () => {
      active = false;
      wsService.disconnect();
    };
  }, [url]);

  const sendMessage = (message: any) => {
    wsService.send(message);
  };

  return {
    isConnected,
    sendMessage,
  };
};
