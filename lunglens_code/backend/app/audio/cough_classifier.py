"""
LungLens — Cough Acoustic Analysis & Pattern Classification Pipeline
Distinct from Whisper Speech-to-Text!
Extracts spectral and temporal acoustic features (MFCCs, Zero-Crossing Rate, Spectral Centroid,
Spectral Rolloff, RMS energy bursts) using soundfile/wave + numpy/scipy signal processing and
computes an interpretable acoustic cough pattern screening summary.

IMPORTANT: This module implements an experimental signal-processing acoustic heuristic.
It is NOT clinically validated on a pathological cough-TB corpus and cannot diagnose Tuberculosis.
"""

import io
import wave
import logging
import numpy as np
from scipy.fft import rfft, rfftfreq
from scipy.fftpack import dct
from typing import Dict, Any

logger = logging.getLogger("lunglens.cough_classifier")

try:
    import soundfile as sf
    SOUNDFILE_AVAILABLE = True
except ImportError:
    sf = None
    SOUNDFILE_AVAILABLE = False

# Optional librosa fallback imported lazily on non-WAV/non-SoundFile codecs only

DISCLAIMER = (
    "Experimental Acoustic Signal Screening Notice: Cough acoustic features are derived via "
    "signal-processing heuristics (MFCC, ZCR, spectral centroid, RMS energy). This pipeline is "
    "NOT clinically validated on a curated TB cough dataset and does not constitute a diagnosis."
)


def _decode_audio_bytes(audio_bytes: bytes) -> tuple[np.ndarray, int]:
    """Decode WAV/FLAC/OGG PCM audio bytes into mono float32 waveform [-1, 1]."""
    if not audio_bytes or len(audio_bytes) < 44:
        raise ValueError("Audio payload too small or empty")

    if SOUNDFILE_AVAILABLE:
        try:
            data, sr = sf.read(io.BytesIO(audio_bytes), dtype="float32", always_2d=False)
            if data.ndim > 1:
                data = np.mean(data, axis=1)
            return data.astype(np.float32), int(sr)
        except Exception:
            pass

    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            sr = wf.getframerate()
            channels = wf.getnchannels()
            frames = wf.readframes(wf.getnframes())
            pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            if channels > 1:
                pcm = pcm.reshape(-1, channels).mean(axis=1)
            return pcm, int(sr)
    except Exception:
        pass

    try:
        import librosa
        data, sr = librosa.load(io.BytesIO(audio_bytes), sr=16000, mono=True)
        return data.astype(np.float32), int(sr)
    except Exception as e:
        raise ValueError(f"Unsupported audio format for acoustic decoding (upload WAV/OGG): {e}") from e


def _compute_mfccs(y: np.ndarray, sr: int, n_mfcc: int = 13, n_fft: int = 512, hop: int = 256, n_mels: int = 26) -> list[float]:
    """Fast NumPy+SciPy Mel-Frequency Cepstral Coefficients without Numba JIT cold-start."""
    if len(y) < n_fft:
        y = np.pad(y, (0, n_fft - len(y)))
    window = np.hanning(n_fft).astype(np.float32)
    frames = []
    for start in range(0, len(y) - n_fft + 1, hop):
        frames.append(y[start:start + n_fft] * window)
    if not frames:
        frames.append(y[:n_fft] * window)
    frame_mat = np.stack(frames, axis=0)
    pow_spec = (np.abs(rfft(frame_mat, axis=1)) ** 2) / n_fft

    low_mel = 0.0
    high_mel = 2595.0 * np.log10(1.0 + (sr / 2.0) / 700.0)
    mel_pts = np.linspace(low_mel, high_mel, n_mels + 2)
    hz_pts = 700.0 * (10.0 ** (mel_pts / 2595.0) - 1.0)
    bins = np.floor((n_fft + 1) * hz_pts / sr).astype(int)

    fbank = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, center, right = bins[m - 1], bins[m], bins[m + 1]
        if center > left:
            fbank[m - 1, left:center] = (np.arange(left, center) - left) / (center - left)
        if right > center:
            fbank[m - 1, center:right] = (right - np.arange(center, right)) / (right - center)

    mel_energies = np.dot(pow_spec, fbank.T)
    mel_energies = np.where(mel_energies <= 1e-10, 1e-10, mel_energies)
    log_mel = np.log(mel_energies)
    coeffs = dct(log_mel, type=2, axis=1, norm="ortho")[:, :n_mfcc]
    return [round(float(x), 3) for x in np.mean(coeffs, axis=0)]


def analyze_cough_acoustics(audio_bytes: bytes) -> Dict[str, Any]:
    """Extract cough acoustic features and return an interpretable screening breakdown."""
    y, sr = _decode_audio_bytes(audio_bytes)
    if len(y) == 0:
        raise ValueError("Audio contains 0 samples")

    # Uniform linear resampling to 16 kHz if high sample rate
    if sr != 16000 and sr > 0:
        new_len = max(int(len(y) * 16000 / sr), 1)
        x_old = np.linspace(0.0, 1.0, len(y), endpoint=False)
        x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
        y = np.interp(x_new, x_old, y).astype(np.float32)
        sr = 16000

    duration_sec = round(float(len(y) / max(sr, 1)), 2)
    peak_amp = float(np.max(np.abs(y)))
    rms_energy = float(np.sqrt(np.mean(y ** 2)))

    if rms_energy < 1e-4:
        return {
            "classification": "insufficient_signal",
            "confidence": 0.0,
            "cough_risk_index": 0.0,
            "duration_seconds": duration_sec,
            "features": {
                "rms_energy": round(rms_energy, 6),
                "peak_amplitude": round(peak_amp, 4),
                "burst_count": 0,
            },
            "interpretation": "Recording appears silent or below microphone sensitivity threshold.",
            "disclaimer": DISCLAIMER,
        }

    y_norm = y / max(peak_amp, 1e-6)
    zcr = float(np.mean(np.abs(np.diff(np.signbit(y_norm).astype(np.int8))))) if len(y_norm) > 1 else 0.0
    freqs = rfftfreq(len(y_norm), d=1.0 / sr)
    mag = np.abs(rfft(y_norm))
    total_mag = float(np.sum(mag)) or 1.0
    centroid = float(np.sum(freqs * mag) / total_mag)
    cum = np.cumsum(mag) / total_mag
    rolloff_idx = int(np.searchsorted(cum, 0.85))
    rolloff = float(freqs[min(rolloff_idx, len(freqs) - 1)])
    mfcc_means = _compute_mfccs(y_norm, sr, n_mfcc=13)

    # Detect acoustic energy bursts (short 40ms frames above adaptive RMS threshold)
    frame_len = max(int(0.04 * sr), 1)
    n_frames = max(len(y_norm) // frame_len, 1)
    frame_rms = [
        float(np.sqrt(np.mean(y_norm[i * frame_len:(i + 1) * frame_len] ** 2)))
        for i in range(n_frames)
    ]
    burst_threshold = max(0.18, float(np.mean(frame_rms)) * 1.4)
    bursts = 0
    in_burst = False
    for fr in frame_rms:
        if fr >= burst_threshold and not in_burst:
            bursts += 1
            in_burst = True
        elif fr < burst_threshold * 0.6:
            in_burst = False

    low_freq_bias = max(0.0, min(1.0, (2800.0 - centroid) / 2000.0))
    burst_factor = min(bursts / 4.0, 1.0)
    energy_factor = min(rms_energy / 0.15, 1.0)
    acoustic_index = round((0.45 * low_freq_bias + 0.35 * burst_factor + 0.20 * energy_factor) * 100.0, 1)

    if bursts == 0 and duration_sec < 0.3:
        label = "inconclusive_short_clip"
        interp = "Audio clip too short or quiet to distinguish cough acoustic phases."
        conf = 0.35
    elif acoustic_index >= 58.0:
        label = "productive_or_resonant_cough_pattern"
        interp = (
            "Acoustic bursts show lower-frequency spectral energy and multiple impulses; "
            "consistent with productive/wet cough characteristics requiring clinical correlation."
        )
        conf = round(min(0.85, 0.55 + (acoustic_index - 58.0) / 100.0), 2)
    else:
        label = "dry_or_non_productive_pattern"
        interp = (
            "Acoustic profile shows brief or higher-frequency spectral energy without sustained "
            "resonant bursts; correlate with symptom duration (>2 weeks)."
        )
        conf = round(min(0.85, 0.55 + (58.0 - acoustic_index) / 100.0), 2)

    return {
        "classification":    label,
        "confidence":        conf,
        "cough_risk_index":  acoustic_index,
        "duration_seconds":  duration_sec,
        "sample_rate_hz":    sr,
        "features": {
            "rms_energy":            round(rms_energy, 5),
            "peak_amplitude":        round(peak_amp, 4),
            "zero_crossing_rate":    round(zcr, 4),
            "spectral_centroid_hz":  round(centroid, 1),
            "spectral_rolloff_hz":   round(rolloff, 1),
            "burst_count":           bursts,
            "mfcc_means":            mfcc_means[:6],
        },
        "interpretation": interp,
        "pipeline":       "LungLens Acoustic Feature Pipeline (Signal Heuristics)",
        "disclaimer":     DISCLAIMER,
    }
