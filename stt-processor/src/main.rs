/// STT Service binary
///
/// Standalone speech-to-text service with HTTP REST API and health check.
/// Exposes POST /transcribe for audio file upload and GET /health.

use stt_processor::{
    AudioFormat, AudioPreprocessor, AudioSample, StreamingConfig, StreamingSTT,
    WhisperConfig, WhisperProcessor, WHISPER_SAMPLE_RATE,
};
use std::sync::Arc;
use tracing::{error, info, warn};
use tracing_subscriber;
use axum::{
    extract::{Multipart, State},
    routing::{get, post},
    Router,
    Json,
    response::IntoResponse,
    http::StatusCode,
};
use serde::{Serialize, Deserialize};

// ============================================
// Types
// ============================================

#[derive(Serialize)]
struct HealthResponse {
    status: String,
    service: String,
    version: String,
}

#[derive(Serialize)]
struct TranscribeResponse {
    text: String,
    confidence: f32,
    language: String,
    duration_ms: u64,
    segments: Vec<SegmentResponse>,
}

#[derive(Serialize)]
struct SegmentResponse {
    start_ms: i64,
    end_ms: i64,
    text: String,
    confidence: f32,
}

#[derive(Serialize)]
struct ErrorResponse {
    error: String,
    detail: Option<String>,
}

// ============================================
// Shared State
// ============================================

struct AppState {
    whisper: Arc<WhisperProcessor>,
}

// ============================================
// Handlers
// ============================================

async fn health_check() -> impl IntoResponse {
    Json(HealthResponse {
        status: "healthy".to_string(),
        service: "stt-service".to_string(),
        version: "1.0.0".to_string(),
    })
}

/// POST /transcribe
///
/// Accepts multipart form data with:
///   - `audio`: audio file (WAV, WebM, or raw PCM)
///   - `language`: optional language code (default: "en-US")
///
/// Returns JSON:
///   { text, confidence, language, duration_ms, segments[] }
async fn transcribe(
    State(state): State<Arc<AppState>>,
    mut multipart: Multipart,
) -> Result<impl IntoResponse, (StatusCode, Json<ErrorResponse>)> {
    let mut audio_bytes: Option<Vec<u8>> = None;
    let mut language = "en".to_string();
    let mut filename = String::new();

    // Parse multipart fields
    while let Ok(Some(field)) = multipart.next_field().await {
        let field_name = field.name().unwrap_or("").to_string();

        match field_name.as_str() {
            "audio" => {
                filename = field.file_name().unwrap_or("audio.wav").to_string();
                audio_bytes = Some(
                    field.bytes().await
                        .map_err(|e| {
                            (StatusCode::BAD_REQUEST, Json(ErrorResponse {
                                error: "Failed to read audio data".to_string(),
                                detail: Some(e.to_string()),
                            }))
                        })?
                        .to_vec()
                );
            }
            "language" => {
                let lang_str = field.text().await.unwrap_or_default();
                if !lang_str.is_empty() {
                    // Handle "en-US" format → extract "en"
                    language = lang_str.split('-').next().unwrap_or("en").to_string();
                }
            }
            _ => {
                // Skip unknown fields
            }
        }
    }

    let audio_data = audio_bytes.ok_or_else(|| {
        (StatusCode::BAD_REQUEST, Json(ErrorResponse {
            error: "No audio file provided".to_string(),
            detail: Some("Include an 'audio' field in the multipart form".to_string()),
        }))
    })?;

    info!(
        "Received transcription request: {} bytes, filename={}, language={}",
        audio_data.len(), filename, language
    );

    // Convert audio bytes to f32 samples
    let samples = decode_audio(&audio_data, &filename).map_err(|e| {
        warn!("Audio decode failed: {}", e);
        (StatusCode::BAD_REQUEST, Json(ErrorResponse {
            error: "Failed to decode audio".to_string(),
            detail: Some(e.to_string()),
        }))
    })?;

    if samples.is_empty() {
        return Err((StatusCode::BAD_REQUEST, Json(ErrorResponse {
            error: "Audio contains no samples".to_string(),
            detail: None,
        })));
    }

    info!("Decoded {} samples ({:.2}s at 16kHz)", samples.len(), samples.len() as f32 / WHISPER_SAMPLE_RATE as f32);

    // Transcribe using Whisper
    let whisper = state.whisper.clone();
    let result = tokio::task::spawn_blocking(move || {
        whisper.transcribe(&samples)
    })
    .await
    .map_err(|e| {
        error!("Transcription task panicked: {}", e);
        (StatusCode::INTERNAL_SERVER_ERROR, Json(ErrorResponse {
            error: "Transcription failed".to_string(),
            detail: Some(e.to_string()),
        }))
    })?
    .map_err(|e| {
        error!("Whisper transcription error: {}", e);
        (StatusCode::INTERNAL_SERVER_ERROR, Json(ErrorResponse {
            error: "Transcription failed".to_string(),
            detail: Some(e.to_string()),
        }))
    })?;

    info!(
        "Transcription complete: \"{}\" (confidence={:.2}, {}ms)",
        result.text, result.confidence, result.processing_time_ms
    );

    Ok(Json(TranscribeResponse {
        text: result.text,
        confidence: result.confidence,
        language: result.language,
        duration_ms: result.processing_time_ms,
        segments: result.segments.into_iter().map(|s| SegmentResponse {
            start_ms: s.start_ms,
            end_ms: s.end_ms,
            text: s.text,
            confidence: s.confidence,
        }).collect(),
    }))
}

// ============================================
// Audio Decoding
// ============================================

/// Decode audio bytes to f32 samples at 16kHz mono.
///
/// Supports:
///   - WAV files (via hound)
///   - Raw PCM i16 LE (fallback for unknown formats)
fn decode_audio(data: &[u8], filename: &str) -> Result<Vec<AudioSample>, String> {
    let ext = filename.rsplit('.').next().unwrap_or("").to_lowercase();

    match ext.as_str() {
        "wav" => decode_wav(data),
        "webm" | "ogg" | "opus" => {
            // WebM/Opus from browser MediaRecorder — attempt WAV decode first
            // (in case the filename is misleading), then fall back to raw PCM
            warn!("WebM/Opus format received — attempting WAV decode as fallback");
            decode_wav(data).or_else(|_| decode_raw_pcm(data))
        }
        _ => {
            // Try WAV first, then raw PCM
            decode_wav(data).or_else(|_| decode_raw_pcm(data))
        }
    }
}

/// Decode WAV file to f32 samples, resampled to 16kHz mono.
fn decode_wav(data: &[u8]) -> Result<Vec<AudioSample>, String> {
    use std::io::Cursor;

    let cursor = Cursor::new(data);
    let reader = hound::WavReader::new(cursor)
        .map_err(|e| format!("WAV parse error: {}", e))?;

    let spec = reader.spec();
    let sample_rate = spec.sample_rate;
    let channels = spec.channels;
    let bits = spec.bits_per_sample;

    info!("WAV: {}Hz, {} ch, {}bit, format={:?}", sample_rate, channels, bits, spec.sample_format);

    // Read samples into f32
    let raw_samples: Vec<f32> = match spec.sample_format {
        hound::SampleFormat::Int => {
            let max_val = (1i64 << (bits - 1)) as f32;
            reader.into_samples::<i32>()
                .filter_map(|s| s.ok())
                .map(|s| s as f32 / max_val)
                .collect()
        }
        hound::SampleFormat::Float => {
            reader.into_samples::<f32>()
                .filter_map(|s| s.ok())
                .collect()
        }
    };

    if raw_samples.is_empty() {
        return Err("WAV file contains no samples".to_string());
    }

    // Use AudioPreprocessor for stereo→mono + resampling
    let input_format = AudioFormat::new(sample_rate, channels, bits);
    let preprocessor = AudioPreprocessor::new(input_format)
        .map_err(|e| format!("Preprocessor error: {}", e))?;

    preprocessor.process(&raw_samples)
        .map_err(|e| format!("Audio processing error: {}", e))
}

/// Decode raw PCM i16 LE bytes to f32 samples at 16kHz mono.
fn decode_raw_pcm(data: &[u8]) -> Result<Vec<AudioSample>, String> {
    if data.len() < 2 {
        return Err("Audio data too short for PCM decode".to_string());
    }

    warn!("Falling back to raw PCM i16 LE decode ({} bytes)", data.len());

    let samples: Vec<f32> = data
        .chunks_exact(2)
        .map(|pair| {
            let sample = i16::from_le_bytes([pair[0], pair[1]]);
            sample as f32 / i16::MAX as f32
        })
        .collect();

    // Assume 16kHz mono (best guess for raw PCM)
    Ok(samples)
}

// ============================================
// Configuration
// ============================================

/// Load Whisper configuration from environment
fn load_whisper_config() -> Result<WhisperConfig, Box<dyn std::error::Error>> {
    let model_path = std::env::var("WHISPER_MODEL_PATH")
        .unwrap_or_else(|_| "models/ggml-base.en.bin".to_string());

    let language = std::env::var("WHISPER_LANGUAGE").unwrap_or_else(|_| "en".to_string());

    let num_threads = std::env::var("WHISPER_THREADS")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or_else(|| std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4));

    let use_gpu = std::env::var("WHISPER_USE_GPU")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(true);

    Ok(WhisperConfig {
        model_path: model_path.into(),
        language,
        num_threads,
        use_gpu,
        translate: false,
        print_progress: false,
        max_segment_length: 1000,
    })
}

// ============================================
// Main
// ============================================

#[tokio::main]
async fn main() {
    // Initialize tracing
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::from_default_env()
                .add_directive("stt_processor=info".parse().unwrap()),
        )
        .init();

    info!("Starting AetherOS STT Service");

    // Load configuration
    let whisper_config = match load_whisper_config() {
        Ok(cfg) => cfg,
        Err(e) => {
            error!("Failed to load Whisper configuration: {}", e);
            std::process::exit(1);
        }
    };

    // Create Whisper processor
    let whisper = match WhisperProcessor::new(whisper_config.clone()) {
        Ok(w) => Arc::new(w),
        Err(e) => {
            error!("Failed to create Whisper processor: {}", e);
            std::process::exit(1);
        }
    };

    info!("Whisper model loaded: {:?}", whisper_config.model_path);
    info!("Language: {}, Threads: {}", whisper_config.language, whisper_config.num_threads);

    // Create shared state
    let state = Arc::new(AppState {
        whisper: whisper.clone(),
    });

    // Build router with routes
    let app = Router::new()
        .route("/health", get(health_check))
        .route("/transcribe", post(transcribe))
        .with_state(state);

    let port = std::env::var("PORT").unwrap_or_else(|_| "8002".to_string());
    let addr = format!("0.0.0.0:{}", port);

    let listener = tokio::net::TcpListener::bind(&addr)
        .await
        .unwrap_or_else(|_| panic!("Failed to bind to {}", addr));

    info!("HTTP server listening on http://{}", addr);
    info!("  GET  /health     - Health check");
    info!("  POST /transcribe - Audio transcription");

    // Start server
    axum::serve(listener, app)
        .await
        .expect("Failed to start HTTP server");

    info!("Shutting down STT service");
}
