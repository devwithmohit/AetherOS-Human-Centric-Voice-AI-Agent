import { useEffect, useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { VoiceVisualizer } from '@components/VoiceVisualizer';
import { ChatWindow } from '@components/ChatWindow';
import { StatusIndicator } from '@components/StatusIndicator';
import { MemoryViewer } from '@components/MemoryViewer';
import { SettingsPanel } from '@components/SettingsPanel';
import { ToolsPanel } from '@components/ToolsPanel';
import { YouTubeProgressNotification } from '@components/YouTubeProgressNotification';
import { ConnectionErrorBanner, ToastNotification } from '@components/ErrorBanner';
import { ThemeToggleCompact } from '@components/ThemeToggle';
import { useAppStore } from '@store/appStore';
import { useVoiceRecording } from '@hooks/useVoiceRecording';
import { useWebSocket } from '@hooks/useWebSocket';
import { useYouTubeAutomation } from '@hooks/useYouTubeAutomation';
import { wsService } from '@services/websocket';

type ActiveView = 'chat' | 'memory' | 'settings' | 'tools';

function App() {
  const status = useAppStore((state) => state.status);
  const micLevel = useAppStore((state) => state.micLevel);

  const [activeView, setActiveView] = useState<ActiveView>('chat');
  const [toast, setToast] = useState<{ type: 'error' | 'success' | 'info'; message: string } | null>(null);

  // Initialize voice recording hook
  const { startRecording, stopRecording, isRecording } = useVoiceRecording();

  // Initialize WebSocket connection (URL handled by wsService from settings)
  const { isConnected } = useWebSocket();

  // Initialize YouTube automation
  const {
    currentProgress,
    isAutomating,
    error: youtubeError,
    closeWindow: closeYouTubeWindow,
  } = useYouTubeAutomation();

  useEffect(() => {
    // Listen for keyboard shortcuts from Electron
    const handleKeyPress = (event: KeyboardEvent) => {
      // Ctrl + ` for wake
      if (event.ctrlKey && event.key === '`') {
        if (isRecording) {
          stopRecording();
        } else {
          startRecording();
        }
      }

      // Ctrl + 1-4 for view switching
      if (event.ctrlKey && ['1', '2', '3', '4'].includes(event.key)) {
        const views: ActiveView[] = ['chat', 'memory', 'tools', 'settings'];
        setActiveView(views[parseInt(event.key) - 1]);
      }
    };

    window.addEventListener('keydown', handleKeyPress);
    return () => window.removeEventListener('keydown', handleKeyPress);
  }, [isRecording, startRecording, stopRecording]);

  const handleRetryConnection = () => {
    setToast({ type: 'info', message: 'Attempting to reconnect...' });
    wsService.connect();
  };

  const getViewIcon = (view: ActiveView) => {
    switch (view) {
      case 'chat':
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
          </svg>
        );
      case 'memory':
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
          </svg>
        );
      case 'tools':
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 3v2m6-2v2M9 19v2m6-2v2M5 9H3m2 6H3m18-6h-2m2 6h-2M7 19h10a2 2 0 002-2V7a2 2 0 00-2-2H7a2 2 0 00-2 2v10a2 2 0 002 2zM9 9h6v6H9V9z" />
          </svg>
        );
      case 'settings':
        return (
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
          </svg>
        );
    }
  };

  return (
    <div className="h-screen bg-gradient-to-br from-slate-950 via-slate-900 to-slate-950 text-white overflow-hidden">
      {/* Connection error banner */}
      <ConnectionErrorBanner isConnected={isConnected} onRetry={handleRetryConnection} />

      {/* Toast notifications */}
      {toast && (
        <ToastNotification
          type={toast.type}
          message={toast.message}
          onClose={() => setToast(null)}
        />
      )}

      {/* Main container */}
      <div className="h-full flex flex-col p-6 gap-4">
        {/* Header with status */}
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

        {/* YouTube Progress Notification */}
        {(currentProgress || youtubeError) && (
          <YouTubeProgressNotification
            message={currentProgress?.message || ''}
            isAutomating={isAutomating}
            error={youtubeError}
            onClose={closeYouTubeWindow}
          />
        )}

        {/* Navigation tabs */}
        <div className="flex items-center gap-2">
          {(['chat', 'memory', 'tools', 'settings'] as ActiveView[]).map((view) => (
            <button
              key={view}
              onClick={() => setActiveView(view)}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg transition-all ${
                activeView === view
                  ? 'bg-gradient-to-r from-primary-600 to-accent-600 text-white shadow-lg'
                  : 'bg-slate-800 text-slate-400 hover:text-white hover:bg-slate-700'
              }`}
            >
              {getViewIcon(view)}
              <span className="font-medium text-sm capitalize">{view}</span>
              {/* Keyboard shortcut hint */}
              {view === 'chat' && (
                <kbd className="ml-auto px-1.5 py-0.5 text-xs bg-slate-700/50 rounded">1</kbd>
              )}
              {view === 'memory' && (
                <kbd className="ml-auto px-1.5 py-0.5 text-xs bg-slate-700/50 rounded">2</kbd>
              )}
              {view === 'tools' && (
                <kbd className="ml-auto px-1.5 py-0.5 text-xs bg-slate-700/50 rounded">3</kbd>
              )}
              {view === 'settings' && (
                <kbd className="ml-auto px-1.5 py-0.5 text-xs bg-slate-700/50 rounded">4</kbd>
              )}
            </button>
          ))}
        </div>

        {/* Voice visualizer (only in chat view) */}
        {activeView === 'chat' && (
          <VoiceVisualizer
            isRecording={status === 'listening'}
            audioLevel={micLevel}
            onWakeWordDetected={() => startRecording()}
          />
        )}

        {/* Content area */}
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

            {activeView === 'memory' && (
              <motion.div
                key="memory"
                initial={{ opacity: 0, x: -20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 20 }}
                transition={{ duration: 0.2 }}
                className="h-full"
              >
                <MemoryViewer />
              </motion.div>
            )}

            {activeView === 'tools' && (
              <motion.div
                key="tools"
                initial={{ opacity: 0, x: -20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 20 }}
                transition={{ duration: 0.2 }}
                className="h-full"
              >
                <ToolsPanel />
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

        {/* Quick actions footer (only in chat view) */}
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
