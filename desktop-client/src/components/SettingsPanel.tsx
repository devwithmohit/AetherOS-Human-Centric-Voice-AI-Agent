import React, { useEffect, useState } from 'react';
import { useAppStore } from '@store/appStore';
import { wsService } from '@services/websocket';

const TTS_VOICE_OPTIONS = [
  { id: 'en-IN-NeerjaNeural', label: 'Neerja (English - India)' },
  { id: 'en-US-GuyNeural', label: 'Guy (English - US)' },
  { id: 'hi-IN-SwaraNeural', label: 'Swara (Hindi - India)' },
];

export const SettingsPanel: React.FC = () => {
  const settings = useAppStore((state) => state.settings);
  const updateSettings = useAppStore((state) => state.updateSettings);
  const resetSettings = useAppStore((state) => state.resetSettings);

  const [localSettings, setLocalSettings] = useState(settings);
  const [savedNotice, setSavedNotice] = useState(false);

  useEffect(() => {
    setLocalSettings(settings);
  }, [settings]);

  const handleSave = () => {
    const endpointChanged =
      localSettings.wsUrl !== settings.wsUrl ||
      localSettings.gatewayUrl !== settings.gatewayUrl;

    updateSettings({
      ...localSettings,
      apiGatewayUrl: localSettings.gatewayUrl,
      voice: localSettings.ttsVoice,
    });

    if (endpointChanged) {
      wsService.reconnect().catch(() => {});
    }

    setSavedNotice(true);
    setTimeout(() => setSavedNotice(false), 2000);
  };

  const handleReset = () => {
    resetSettings();
  };

  return (
    <div className="flex flex-col h-full bg-slate-900 rounded-xl shadow-2xl overflow-hidden">
      <div className="px-6 py-4 bg-gradient-to-r from-slate-800 to-slate-700 border-b border-slate-600 flex items-center justify-between">
        <div>
          <h2 className="text-white font-semibold">Settings</h2>
          <p className="text-xs text-slate-400">Persisted locally in your desktop client</p>
        </div>
        {savedNotice && (
          <span className="text-xs font-medium text-emerald-400 bg-emerald-500/10 border border-emerald-500/30 px-2.5 py-1 rounded-full">
            Saved
          </span>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-6 space-y-6">
        <section className="space-y-4">
          <h3 className="text-sm font-semibold text-slate-300">Brain Server Connection</h3>

          <div>
            <label className="block text-sm text-slate-400 mb-2">Gateway URL</label>
            <input
              type="text"
              value={localSettings.gatewayUrl}
              onChange={(e) =>
                setLocalSettings({
                  ...localSettings,
                  gatewayUrl: e.target.value,
                  apiGatewayUrl: e.target.value,
                })
              }
              className="w-full px-4 py-2 bg-slate-800 text-white rounded-lg border border-slate-700 focus:border-primary-500 focus:outline-none"
              placeholder="http://127.0.0.1:8000"
            />
          </div>

          <div>
            <label className="block text-sm text-slate-400 mb-2">WebSocket URL</label>
            <input
              type="text"
              value={localSettings.wsUrl}
              onChange={(e) => setLocalSettings({ ...localSettings, wsUrl: e.target.value })}
              className="w-full px-4 py-2 bg-slate-800 text-white rounded-lg border border-slate-700 focus:border-primary-500 focus:outline-none"
              placeholder="ws://127.0.0.1:8000/ws"
            />
          </div>
        </section>

        <section className="space-y-4">
          <h3 className="text-sm font-semibold text-slate-300">Two-Way Voice (edge-tts)</h3>

          <div className="flex items-center justify-between">
            <div>
              <label className="text-sm text-slate-300">Enable Voice Replies</label>
              <p className="text-xs text-slate-500">
                Synthesize and play spoken responses from brain-server
              </p>
            </div>
            <button
              onClick={() =>
                setLocalSettings({
                  ...localSettings,
                  voiceReplyEnabled: !localSettings.voiceReplyEnabled,
                })
              }
              className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
                localSettings.voiceReplyEnabled ? 'bg-primary-600' : 'bg-slate-700'
              }`}
            >
              <span
                className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                  localSettings.voiceReplyEnabled ? 'translate-x-6' : 'translate-x-1'
                }`}
              />
            </button>
          </div>

          <div>
            <label className="block text-sm text-slate-400 mb-2">TTS Voice</label>
            <select
              value={localSettings.ttsVoice}
              onChange={(e) =>
                setLocalSettings({
                  ...localSettings,
                  ttsVoice: e.target.value,
                  voice: e.target.value,
                })
              }
              className="w-full px-4 py-2 bg-slate-800 text-white rounded-lg border border-slate-700 focus:border-primary-500 focus:outline-none"
            >
              {TTS_VOICE_OPTIONS.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
          </div>
        </section>

        <section className="space-y-4">
          <h3 className="text-sm font-semibold text-slate-300">Appearance</h3>
          <div className="grid grid-cols-3 gap-2">
            {(['light', 'dark', 'auto'] as const).map((theme) => (
              <button
                key={theme}
                onClick={() => setLocalSettings({ ...localSettings, theme })}
                className={`px-4 py-2 rounded-lg text-sm capitalize transition-colors ${
                  localSettings.theme === theme
                    ? 'bg-primary-600 text-white'
                    : 'bg-slate-800 text-slate-400 hover:text-white border border-slate-700'
                }`}
              >
                {theme}
              </button>
            ))}
          </div>
        </section>
      </div>

      <div className="px-6 py-4 bg-slate-800 border-t border-slate-700 flex gap-3">
        <button
          onClick={handleReset}
          className="flex-1 px-4 py-2 bg-slate-700 hover:bg-slate-600 text-slate-300 rounded-lg font-medium transition-colors"
        >
          Reset Defaults
        </button>
        <button
          onClick={handleSave}
          className="flex-1 px-4 py-2 bg-gradient-to-r from-primary-600 to-accent-600 hover:from-primary-700 hover:to-accent-700 text-white rounded-lg font-medium transition-all shadow-lg"
        >
          Save Changes
        </button>
      </div>
    </div>
  );
};
