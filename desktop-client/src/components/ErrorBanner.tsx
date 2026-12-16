import React from 'react';
import { motion, AnimatePresence } from 'framer-motion';

export interface ErrorBannerProps {
  type: 'error' | 'warning' | 'info' | 'success';
  message: string;
  title?: string;
  actionLabel?: string;
  onAction?: () => void;
  onClose?: () => void;
  autoClose?: boolean;
  autoCloseDuration?: number;
  icon?: React.ReactNode;
}

export const ErrorBanner: React.FC<ErrorBannerProps> = ({
  type,
  message,
  title,
  actionLabel,
  onAction,
  onClose,
  autoClose = false,
  autoCloseDuration = 5000,
  icon,
}) => {
  const [isVisible, setIsVisible] = React.useState(true);

  React.useEffect(() => {
    if (autoClose) {
      const timer = setTimeout(() => {
        setIsVisible(false);
        setTimeout(() => onClose?.(), 300);
      }, autoCloseDuration);
      return () => clearTimeout(timer);
    }
  }, [autoClose, autoCloseDuration, onClose]);

  const handleClose = () => {
    setIsVisible(false);
    setTimeout(() => onClose?.(), 300);
  };

  const getTypeStyles = () => {
    switch (type) {
      case 'error':
        return {
          bg: 'bg-red-600/90',
          border: 'border-red-500',
          icon: (
            <svg className="w-6 h-6" fill="currentColor" viewBox="0 0 20 20">
              <path
                fillRule="evenodd"
                d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z"
                clipRule="evenodd"
              />
            </svg>
          ),
        };
      case 'warning':
        return {
          bg: 'bg-yellow-600/90',
          border: 'border-yellow-500',
          icon: (
            <svg className="w-6 h-6" fill="currentColor" viewBox="0 0 20 20">
              <path
                fillRule="evenodd"
                d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z"
                clipRule="evenodd"
              />
            </svg>
          ),
        };
      case 'info':
        return {
          bg: 'bg-blue-600/90',
          border: 'border-blue-500',
          icon: (
            <svg className="w-6 h-6" fill="currentColor" viewBox="0 0 20 20">
              <path
                fillRule="evenodd"
                d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7-4a1 1 0 11-2 0 1 1 0 012 0zM9 9a1 1 0 000 2v3a1 1 0 001 1h1a1 1 0 100-2v-3a1 1 0 00-1-1H9z"
                clipRule="evenodd"
              />
            </svg>
          ),
        };
      case 'success':
        return {
          bg: 'bg-green-600/90',
          border: 'border-green-500',
          icon: (
            <svg className="w-6 h-6" fill="currentColor" viewBox="0 0 20 20">
              <path
                fillRule="evenodd"
                d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
                clipRule="evenodd"
              />
            </svg>
          ),
        };
    }
  };

  const styles = getTypeStyles();

  return (
    <AnimatePresence>
      {isVisible && (
        <motion.div
          className={`fixed top-4 right-4 max-w-md ${styles.bg} backdrop-blur border ${styles.border} rounded-lg shadow-2xl z-50 overflow-hidden`}
          initial={{ opacity: 0, y: -50, scale: 0.9 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: -50, scale: 0.9 }}
          transition={{ duration: 0.3, ease: 'easeOut' }}
        >
          {/* Progress bar for auto-close */}
          {autoClose && (
            <motion.div
              className="absolute top-0 left-0 h-1 bg-white/30"
              initial={{ width: '100%' }}
              animate={{ width: '0%' }}
              transition={{ duration: autoCloseDuration / 1000, ease: 'linear' }}
            />
          )}

          <div className="p-4 flex items-start gap-3">
            {/* Icon */}
            <div className="flex-shrink-0 text-white">
              {icon || styles.icon}
            </div>

            {/* Content */}
            <div className="flex-1 min-w-0">
              {title && (
                <h3 className="text-white font-semibold mb-1">{title}</h3>
              )}
              <p className="text-white/90 text-sm leading-relaxed">{message}</p>

              {/* Action button */}
              {actionLabel && onAction && (
                <button
                  onClick={onAction}
                  className="mt-3 px-4 py-2 bg-white/20 hover:bg-white/30 text-white text-sm font-medium rounded transition-colors"
                >
                  {actionLabel}
                </button>
              )}
            </div>

            {/* Close button */}
            {onClose && (
              <button
                onClick={handleClose}
                className="flex-shrink-0 p-1 hover:bg-white/10 rounded transition-colors text-white"
              >
                <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            )}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
};

// Higher-level component for connection errors
interface ConnectionErrorBannerProps {
  isConnected: boolean;
  onRetry?: () => void;
}

export const ConnectionErrorBanner: React.FC<ConnectionErrorBannerProps> = ({
  isConnected,
  onRetry,
}) => {
  if (isConnected) return null;

  return (
    <ErrorBanner
      type="error"
      title="Connection Lost"
      message="Unable to connect to the backend server. Please check if the services are running."
      actionLabel="Retry Connection"
      onAction={onRetry}
      icon={
        <motion.div
          className="w-6 h-6"
          animate={{ opacity: [1, 0.3, 1] }}
          transition={{ duration: 2, repeat: Infinity }}
        >
          <svg fill="currentColor" viewBox="0 0 20 20">
            <path
              fillRule="evenodd"
              d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7 4a1 1 0 11-2 0 1 1 0 012 0zm-1-9a1 1 0 00-1 1v4a1 1 0 102 0V6a1 1 0 00-1-1z"
              clipRule="evenodd"
            />
          </svg>
        </motion.div>
      }
    />
  );
};

// Toast-style notification (auto-closes)
interface ToastNotificationProps {
  type: ErrorBannerProps['type'];
  message: string;
  duration?: number;
  onClose: () => void;
}

export const ToastNotification: React.FC<ToastNotificationProps> = ({
  type,
  message,
  duration = 3000,
  onClose,
}) => {
  return (
    <ErrorBanner
      type={type}
      message={message}
      autoClose
      autoCloseDuration={duration}
      onClose={onClose}
    />
  );
};
