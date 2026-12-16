import { useState, useRef, useCallback } from 'react';
import { useAppStore } from '@store/appStore';
import { apiClient } from '@services/api';
import { audioService } from '@services/audio';
import { wsService } from '@services/websocket';

const SILENCE_THRESHOLD = 10;
const SILENCE_DURATION = 2000;
const MIN_RECORDING_DURATION = 500;

export const useVoiceRecording = () => {
  const [isRecording, setIsRecording] = useState(false);
  const isRecordingRef = useRef(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const animationFrameRef = useRef<number>();

  const silenceStartRef = useRef<number | null>(null);
  const recordingStartRef = useRef<number>(0);

  const setStatus = useAppStore((state) => state.setStatus);
  const setMicLevel = useAppStore((state) => state.setMicLevel);
  const addMessage = useAppStore((state) => state.addMessage);

  const stopRecording = useCallback(() => {
    if (mediaRecorderRef.current && isRecordingRef.current) {
      mediaRecorderRef.current.stop();
      setIsRecording(false);
      isRecordingRef.current = false;

      if (animationFrameRef.current) {
        cancelAnimationFrame(animationFrameRef.current);
      }
      setMicLevel(0);
    }
  }, [setMicLevel]);

  const startRecording = useCallback(async () => {
    try {
      // Barge-in: stop Jarvis TTS playback immediately when user starts speaking
      audioService.stopPlayback();

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      const audioContext = new AudioContext();
      audioContextRef.current = audioContext;
      const source = audioContext.createMediaStreamSource(stream);
      const analyser = audioContext.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      analyserRef.current = analyser;

      const mediaRecorder = new MediaRecorder(stream, {
        mimeType: 'audio/webm;codecs=opus',
      });
      mediaRecorderRef.current = mediaRecorder;
      audioChunksRef.current = [];

      mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data);
        }
      };

      mediaRecorder.onstop = async () => {
        const audioBlob = new Blob(audioChunksRef.current, { type: 'audio/webm' });

        try {
          setStatus('processing');
          const result = await apiClient.transcribeAudio(audioBlob);
          const transcribedText = result.text || result.transcript;

          if (transcribedText) {
            const { voiceReplyEnabled, ttsVoice } = useAppStore.getState().settings;
            addMessage({
              role: 'user',
              content: transcribedText,
            });
            wsService.send({
              type: 'message',
              text: transcribedText,
              voice_reply: voiceReplyEnabled,
              voice: ttsVoice,
            });
          }

          setStatus('idle');
        } catch {
          addMessage({
            role: 'system',
            content: 'Failed to process voice input. Please try again.',
          });
          setStatus('idle');
        }

        stream.getTracks().forEach((track) => track.stop());
        if (audioContextRef.current) {
          audioContextRef.current.close();
          audioContextRef.current = null;
        }
        audioChunksRef.current = [];
        silenceStartRef.current = null;
      };

      mediaRecorder.start();
      setIsRecording(true);
      isRecordingRef.current = true;
      setStatus('listening');
      recordingStartRef.current = Date.now();
      silenceStartRef.current = null;

      const updateAudioLevel = () => {
        if (!analyserRef.current || !isRecordingRef.current) return;

        const dataArray = new Uint8Array(analyserRef.current.frequencyBinCount);
        analyserRef.current.getByteFrequencyData(dataArray);

        const average = dataArray.reduce((a, b) => a + b) / dataArray.length;
        const level = Math.min((average / 128) * 100, 100);
        setMicLevel(level);

        const recordingDuration = Date.now() - recordingStartRef.current;

        if (level < SILENCE_THRESHOLD) {
          if (silenceStartRef.current === null) {
            silenceStartRef.current = Date.now();
          } else if (
            Date.now() - silenceStartRef.current >= SILENCE_DURATION &&
            recordingDuration >= MIN_RECORDING_DURATION
          ) {
            stopRecording();
            return;
          }
        } else {
          silenceStartRef.current = null;
        }

        if (isRecordingRef.current) {
          animationFrameRef.current = requestAnimationFrame(updateAudioLevel);
        }
      };

      updateAudioLevel();
    } catch {
      addMessage({
        role: 'system',
        content: 'Microphone access denied or unavailable.',
      });
      setStatus('idle');
    }
  }, [setStatus, setMicLevel, addMessage, stopRecording]);

  return {
    isRecording,
    startRecording,
    stopRecording,
  };
};
