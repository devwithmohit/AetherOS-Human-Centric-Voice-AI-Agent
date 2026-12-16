import React from 'react';
import { motion, AnimatePresence } from 'framer-motion';

interface YouTubeProgressNotificationProps {
  message: string;
  isAutomating: boolean;
  error?: string | null;
  onClose?: () => void;
}

export const YouTubeProgressNotification: React.FC<YouTubeProgressNotificationProps> = ({
  message,
  isAutomating,
  error,
  onClose,
}) => {
  if (!message && !error) return null;

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0, y: -20 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -20 }}
        className={`mx-4 mt-4 mb-2 px-4 py-3 rounded-lg shadow-lg ${
          error
            ? 'bg-red-500/20 border border-red-500/30'
            : 'bg-blue-500/20 border border-blue-500/30'
        }`}
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3 flex-1">
            {/* Loading spinner or status icon */}
            {isAutomating ? (
              <div className="relative w-5 h-5">
                <motion.div
                  animate={{ rotate: 360 }}
                  transition={{ duration: 1, repeat: Infinity, ease: 'linear' }}
                  className="w-5 h-5 border-2 border-blue-400 border-t-transparent rounded-full"
                />
              </div>
            ) : error ? (
              <div className="w-5 h-5 flex items-center justify-center text-red-400">
                <span className="text-lg">❌</span>
              </div>
            ) : (
              <div className="w-5 h-5 flex items-center justify-center text-green-400">
                <span className="text-lg">✅</span>
              </div>
            )}

            {/* Message text */}
            <span className={`font-medium ${error ? 'text-red-200' : 'text-blue-200'}`}>
              {error || message}
            </span>
          </div>

          {/* Close button (only show when not automating) */}
          {!isAutomating && onClose && (
            <button
              onClick={onClose}
              className={`ml-2 p-1 rounded hover:bg-opacity-20 transition-colors ${
                error ? 'hover:bg-red-400' : 'hover:bg-blue-400'
              }`}
              aria-label="Close"
            >
              <svg className={`w-4 h-4 ${error ? 'text-red-300' : 'text-blue-300'}`} fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          )}
        </div>

        {/* Progress bar for automation */}
        {isAutomating && (
          <motion.div
            className="mt-2 h-1 bg-blue-900 rounded-full overflow-hidden"
          >
            <motion.div
              className="h-full bg-gradient-to-r from-blue-500 to-blue-400"
              initial={{ width: '0%' }}
              animate={{ width: '100%' }}
              transition={{ duration: 2, ease: 'easeInOut' }}
            />
          </motion.div>
        )}
      </motion.div>
    </AnimatePresence>
  );
};
