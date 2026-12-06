import json
import threading

import numpy as np

from vozi import recorder


def test_to_float_s16le_odd_and_riff():
    samples = np.array([-32768, 0, 16384, 32767], dtype="<i2")
    raw = samples.tobytes()
    out = recorder.to_float(raw + b"\xff")  # byte suelto al final se ignora
    assert len(out) == 4
    assert np.isclose(out[0], -1.0)
    assert np.isclose(out[1], 0.0)
    assert np.isclose(out[2], 0.5)

    riff = b"RIFF" + b"\x00" * 40 + raw
    assert np.allclose(recorder.to_float(riff), out)


def test_audio_buffer_concurrent():
    buf = recorder.AudioBuffer()

    def writer():
        for _ in range(100):
            buf.append(b"\x01\x00" * 50)

    def reader():
        for _ in range(100):
            _ = buf.slice_bytes(10)
            _ = len(buf)

    t1 = threading.Thread(target=writer)
    t2 = threading.Thread(target=reader)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert len(buf.read_all()) == 100 * 100


def test_recorder_uses_raw_flag(monkeypatch):
    captured = {}

    class FakeProc:
        def __init__(self, cmd, stdout=None, stderr=None):
            captured["cmd"] = cmd
            self.stdout = self
            self.stderr = self

        def fileno(self):
            return 0

        def send_signal(self, sig):
            pass

        def wait(self, timeout=None):
            return 0

        def read(self):
            return b""

        def close(self):
            pass

    monkeypatch.setattr(recorder.os, "read", lambda fd, n: b"")
    monkeypatch.setattr(recorder.subprocess, "Popen", FakeProc)
    rec = recorder.Recorder(device="my-mic")
    rec.start()
    rec.stop()

    assert "--raw" in captured["cmd"]
    assert "--target" in captured["cmd"]
    assert "my-mic" in captured["cmd"]


def test_list_sources_parses_json_string_and_dict(monkeypatch):
    for meta_val in ({"name": "mic.usb"}, json.dumps({"name": "mic.usb"})):
        dump = [
            {
                "type": "PipeWire:Interface:Metadata",
                "props": {"metadata.name": "default"},
                "metadata": [{"key": "default.audio.source", "value": meta_val}],
            },
            {
                "id": 42,
                "type": "PipeWire:Interface:Node",
                "info": {"props": {"media.class": "Audio/Source", "node.name": "mic.usb", "node.description": "USB"}},
            },
        ]

        class FakeCompleted:
            stdout = json.dumps(dump)

        monkeypatch.setattr(recorder.subprocess, "run", lambda *a, **kw: FakeCompleted())
        srcs = recorder.list_sources()
        assert srcs == [{"id": 42, "name": "mic.usb", "description": "USB", "default": True}]
