import { useEffect, useState } from 'react';

interface YouTubeProgress {
  action: string;
  message: string;
  timestamp: Date;
}

interface YouTubeState {
  isOpen: boolean;
  isAutomating: boolean;
  currentProgress: YouTubeProgress | null;
  error: string | null;
  progressHistory: YouTubeProgress[];
}

export const useYouTubeAutomation = () => {
  const [state, setState] = useState<YouTubeState>({
    isOpen: false,
    isAutomating: false,
    currentProgress: null,
    error: null,
    progressHistory: [],
  });

  useEffect(() => {
    if (!window.electron?.youtube) {
      return;
    }

    // Listen for progress updates
    window.electron.youtube.onProgress((data: { action: string; message: string }) => {
      const progress: YouTubeProgress = {
        action: data.action,
        message: data.message,
        timestamp: new Date(),
      };

      setState((prev) => ({
        ...prev,
        isAutomating: true,
        currentProgress: progress,
        progressHistory: [...prev.progressHistory, progress],
      }));
    });

    // Listen for completion
    window.electron.youtube.onComplete((data: { message: string }) => {
      const progress: YouTubeProgress = {
        action: 'complete',
        message: data.message,
        timestamp: new Date(),
      };

      setState((prev) => ({
        ...prev,
        isAutomating: false,
        currentProgress: progress,
        progressHistory: [...prev.progressHistory, progress],
      }));

      // Clear progress after 3 seconds
      setTimeout(() => {
        setState((prev) => ({
          ...prev,
          currentProgress: null,
        }));
      }, 3000);
    });

    // Listen for errors
    window.electron.youtube.onError((data: { action: string; error: string }) => {
      setState((prev) => ({
        ...prev,
        isAutomating: false,
        error: `Failed at ${data.action}: ${data.error}`,
        currentProgress: null,
      }));

      // Clear error after 5 seconds
      setTimeout(() => {
        setState((prev) => ({
          ...prev,
          error: null,
        }));
      }, 5000);
    });

    // Listen for window closed
    window.electron.youtube.onWindowClosed(() => {
      setState({
        isOpen: false,
        isAutomating: false,
        currentProgress: null,
        error: null,
        progressHistory: [],
      });
    });

    // Check initial state
    window.electron.youtube.getState().then((result: { isOpen: boolean }) => {
      setState((prev) => ({
        ...prev,
        isOpen: result.isOpen,
      }));
    });

    // Cleanup: remove all YouTube listeners on unmount
    return () => {
      if (window.electron?.removeAllListeners) {
        window.electron.removeAllListeners('youtube:progress');
        window.electron.removeAllListeners('youtube:complete');
        window.electron.removeAllListeners('youtube:error');
        window.electron.removeAllListeners('youtube:window-closed');
      }
    };
  }, []);

  const closeWindow = async () => {
    if (window.electron?.youtube) {
      await window.electron.youtube.close();
      setState({
        isOpen: false,
        isAutomating: false,
        currentProgress: null,
        error: null,
        progressHistory: [],
      });
    }
  };

  const clearHistory = () => {
    setState((prev) => ({
      ...prev,
      progressHistory: [],
    }));
  };

  return {
    ...state,
    closeWindow,
    clearHistory,
  };
};
