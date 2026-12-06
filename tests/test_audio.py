import numpy as np

from vozi.audio import SAMPLE_RATE, highpass, level_dbfs, normalize, preprocess


def test_level_dbfs_empty_and_sine():
    assert level_dbfs(np.zeros(0, dtype=np.float32)) == -120.0
    t = np.arange(SAMPLE_RATE, dtype=np.float32) / SAMPLE_RATE
    sine = 0.5 * np.sin(2 * np.pi * 440 * t)
    lvl = level_dbfs(sine)
    assert -7.0 < lvl < -5.5


def test_highpass_attenuates_rumble_preserves_voice():
    t = np.arange(SAMPLE_RATE, dtype=np.float32) / SAMPLE_RATE
    rumble = 0.4 * np.sin(2 * np.pi * 25 * t) + 0.1  # 25 Hz + DC offset
    voice = 0.4 * np.sin(2 * np.pi * 400 * t)

    hp_rumble = highpass(rumble)
    hp_voice = highpass(voice)

    assert np.max(np.abs(hp_rumble)) < 0.02
    assert abs(float(np.mean(hp_rumble))) < 1e-4
    assert np.sqrt(np.mean(hp_voice**2)) > 0.95 * np.sqrt(np.mean(voice**2))


def test_normalize_lifts_quiet_speech_and_ignores_silence():
    t = np.arange(SAMPLE_RATE, dtype=np.float32) / SAMPLE_RATE
    quiet_speech = 0.03 * np.sin(2 * np.pi * 300 * t)  # ~ -30 dBFS
    silence = 0.001 * np.sin(2 * np.pi * 300 * t)  # ~ -60 dBFS

    norm_speech = normalize(quiet_speech)
    norm_silence = normalize(silence)

    assert level_dbfs(norm_speech) > -11.0
    assert np.max(np.abs(norm_speech)) <= 1.0
    assert np.allclose(norm_silence, silence, atol=1e-6)


def test_preprocess_empty_and_no_clipping():
    assert preprocess(np.zeros(0, dtype=np.float32)).size == 0
    t = np.arange(SAMPLE_RATE, dtype=np.float32) / SAMPLE_RATE
    sig = 0.05 * np.sin(2 * np.pi * 300 * t) + 0.2 * np.sin(2 * np.pi * 20 * t)
    out = preprocess(sig)
    assert out.dtype == np.float32
    assert np.max(np.abs(out)) <= 1.0
    assert level_dbfs(out) > -11.0
