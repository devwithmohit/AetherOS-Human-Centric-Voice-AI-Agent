import { useAppStore } from '@store/appStore';

/**
 * Audio encoding, decoding, and queued TTS playback utilities for desktop client.
 */
export class AudioService {
  private playbackQueue: string[] = [];
  private currentAudio: HTMLAudioElement | null = null;
  private isPlayingQueue = false;

  /**
   * Enqueue a base64-encoded MP3 audio clip for sequential playback.
   */
  enqueueBase64Mp3(base64Audio: string): void {
    if (!base64Audio) return;
    const dataUrl = base64Audio.startsWith('data:')
      ? base64Audio
      : `data:audio/mpeg;base64,${base64Audio}`;
    this.playbackQueue.push(dataUrl);
    if (!this.isPlayingQueue) {
      void this.processQueue();
    }
  }

  /**
   * Immediately stop current TTS playback and clear pending clips (barge-in support).
   */
  stopPlayback(): void {
    this.playbackQueue = [];
    if (this.currentAudio) {
      this.currentAudio.pause();
      this.currentAudio.currentTime = 0;
      this.currentAudio = null;
    }
    this.isPlayingQueue = false;
    useAppStore.getState().setSpeaking(false);
  }

  private async processQueue(): Promise<void> {
    if (this.isPlayingQueue) return;
    this.isPlayingQueue = true;
    useAppStore.getState().setSpeaking(true);

    try {
      while (this.playbackQueue.length > 0) {
        const nextUrl = this.playbackQueue.shift();
        if (!nextUrl) continue;
        await this.playSingleElement(nextUrl);
      }
    } finally {
      this.isPlayingQueue = false;
      this.currentAudio = null;
      useAppStore.getState().setSpeaking(false);
    }
  }

  private playSingleElement(url: string): Promise<void> {
    return new Promise((resolve) => {
      const audio = new Audio(url);
      this.currentAudio = audio;

      const finish = () => {
        if (this.currentAudio === audio) {
          this.currentAudio = null;
        }
        resolve();
      };

      audio.onended = finish;
      audio.onerror = finish;
      audio.play().catch(finish);
    });
  }

  base64ToBlob(base64: string, mimeType: string = 'audio/mpeg'): Blob {
    const byteString = atob(base64);
    const arrayBuffer = new ArrayBuffer(byteString.length);
    const uint8Array = new Uint8Array(arrayBuffer);

    for (let i = 0; i < byteString.length; i++) {
      uint8Array[i] = byteString.charCodeAt(i);
    }

    return new Blob([arrayBuffer], { type: mimeType });
  }
}

export const audioService = new AudioService();
