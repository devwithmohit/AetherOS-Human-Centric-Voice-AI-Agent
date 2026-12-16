import { useEffect, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { VoiceVisualizer } from '@components/VoiceVisualizer';
import { ChatWindow } from '@components/ChatWindow';
import { StatusIndicator } from '@components/StatusIndicator';
import { SettingsPanel } from '@components/SettingsPanel';
import { ConnectionErrorBanner, ToastNotification } from '@components/ErrorBanner';
import { ThemeToggleCompact } from '@components/ThemeToggle';
import { useAppStore } from '@store/appStore';
import { useVoiceRecording } from '@hooks/useVoiceRecording';
import { useWebSocket } from '@hooks/useWebSocket';
import { wsService } from '@services/websocket';

type ActiveView = 'chat' | 'settings';

function App() {
  const status = useAppStore((state) => state.status);
  const isSpeaking = useAppStore((state) => state.isSpeaking);
  const micLevel = useAppStore((state) => state.micLevel);

  const [activeView, setActiveView] = useState<ActiveView>('chat');
  const [toast, setToast] = useState<{ type: 'error' | 'success' | 'info'; message: string } | null>(null);

  const { startRecording, stopRecording, isRecording } = useVoiceRecording();
  const { isConnected } = useWebSocket();

  useEffect(() => {
    const handleKeyPress = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.key === '`') {
        if (isRecording) {
          stopRecording();
        } else {
          startRecording();
        }
      }

      if (event.ctrlKey && event.key === '1') {
        setActiveView('chat');
      } else if (event.ctrlKey && event.key === '2') {
        setActiveView('settings');
      }
    };

    window.addEventListener('keydown', handleKeyPress);
    return () => window.removeEventListener('keydown', handleKeyPress);
  }, [isRecording, startRecording, stopRecording]);

  const handleRetryConnection = () => {
    setToast({ type: 'info', message: 'Attempting to reconnect...' });
    wsService.connect();
  };

  return (
    <div className="h-screen bg-gradient-to-br from-slate-950 via-slate-900 to-slate-950 text-white overflow-hidden">
      <ConnectionErrorBanner isConnected={isConnected} onRetry={handleRetryConnection} />

      {toast && (
        <ToastNotification
          type={toast.type}
          message={toast.message}
          onClose={() => setToast(null)}
        />
      )}

      <div className="h-full flex flex-col p-6 gap-4">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-primary-500 to-accent-500 flex items-center justify-center shadow-lg">
              <span className="text-white font-bold text-2xl">A</span>
            </div>
            <div>
              <h1 className="text-2xl font-bold bg-gradient-to-r from-primary-400 to-accent-400 bg-clip-text text-transparent">
                Aether
              </h1>
              <p className="text-sm text-slate-500">AI Voice Assistant</p>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <ThemeToggleCompact />
            <StatusIndicator />
          </div>
        </div>

        {/* Navigation tabs */}
        <div className="flex items-center gap-2">
          {(['chat', 'settings'] as ActiveView[]).map((view, idx) => (
            <button
              key={view}
              onClick={() => setActiveView(view)}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg transition-all ${
                activeView === view
                  ? 'bg-gradient-to-r from-primary-600 to-accent-600 text-white shadow-lg'
                  : 'bg-slate-800 text-slate-400 hover:text-white hover:bg-slate-700'
              }`}
            >
              <span className="font-medium text-sm capitalize">{view}</span>
              <kbd className="ml-auto px-1.5 py-0.5 text-xs bg-slate-700/50 rounded">{idx + 1}</kbd>
            </button>
          ))}
        </div>

        {activeView === 'chat' && (
          <VoiceVisualizer
            isRecording={status === 'listening'}
            isSpeaking={isSpeaking || status === 'speaking'}
            audioLevel={micLevel}
          />
        )}

        <div className="flex-1 min-h-0">
          <AnimatePresence mode="wait">
            {activeView === 'chat' && (
              <motion.div
                key="chat"
                initial={{ opacity: 0, x: -20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 20 }}
                transition={{ duration: 0.2 }}
                className="h-full"
              >
                <ChatWindow />
              </motion.div>
            )}

            {activeView === 'settings' && (
              <motion.div
                key="settings"
                initial={{ opacity: 0, x: -20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 20 }}
                transition={{ duration: 0.2 }}
                className="h-full"
              >
                <SettingsPanel />
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {activeView === 'chat' && (
          <div className="flex items-center justify-center gap-4">
            <button
              onClick={() => {
                if (isRecording) {
                  stopRecording();
                } else {
                  startRecording();
                }
              }}
              className={`px-6 py-3 rounded-xl font-semibold transition-all shadow-lg ${
                isRecording
                  ? 'bg-red-600 hover:bg-red-700'
                  : 'bg-gradient-to-r from-primary-600 to-accent-600 hover:from-primary-700 hover:to-accent-700'
              }`}
            >
              {isRecording ? 'Stop Listening' : 'Start Listening'}
            </button>

            <div className="text-xs text-slate-500">
              Press <kbd className="px-2 py-1 bg-slate-700 rounded text-xs">Ctrl + `</kbd> to toggle
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default App;
