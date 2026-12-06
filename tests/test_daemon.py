import numpy as np

from vozi.config import Config
from vozi.daemon import Daemon, Session
from vozi.recorder import AudioBuffer


def _make_daemon(monkeypatch):
    monkeypatch.setattr("vozi.daemon.Engine", lambda cfg: type("E", (), {"loaded": True, "load": lambda s: 0.0})())
    monkeypatch.setattr("vozi.daemon.Output", lambda cfg: type("O", (), {"keyboard": None, "paste_error": "", "close": lambda s: None})())
    monkeypatch.setattr("vozi.daemon.Feedback", lambda cfg: type("F", (), {"sound": lambda s, e: None, "notify": lambda s, *a, **kw: None})())
    return Daemon(Config())


def test_daemon_state_transitions(monkeypatch):
    d = _make_daemon(monkeypatch)
    assert d.handle("stop") == "no estaba grabando"
    assert d.handle("cancel") == "no estaba grabando"

    started = {"n": 0}
    monkeypatch.setattr(d.recorder, "start", lambda: started.__setitem__("n", started["n"] + 1) or setattr(d.recorder, "_proc", object()))
    monkeypatch.setattr(d.recorder, "cancel", lambda: setattr(d.recorder, "_proc", None))

    assert d.handle("toggle") == "grabando"
    assert "grabando" in d.handle("status")
    assert d.handle("cancel") == "cancelado"
    assert "listo" in d.handle("status")


def test_stream_slices_only_unprocessed_bytes(monkeypatch):
    d = _make_daemon(monkeypatch)
    buf = AudioBuffer()
    sample_chunk = (np.ones(16000 * 12, dtype="<i2") * 1000).tobytes()  # 12 s
    buf.append(sample_chunk)

    sess = Session(buf)
    sess.done = 16000 * 2  # 2 s ya procesados
    sliced_lengths = []

    def fake_find_cut(audio, min_s=10.0):
        sliced_lengths.append(len(audio))
        sess.ended.set()
        return 16000 * 5

    d.engine.find_cut = fake_find_cut
    d.engine.transcribe = lambda audio, context="": "fragmento"

    orig_wait = sess.ended.wait
    calls = {"n": 0}

    def fast_wait(timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return False
        return orig_wait(0)

    sess.ended.wait = fast_wait
    d._stream(sess)
    assert sliced_lengths == [16000 * 10]
