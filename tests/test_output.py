import subprocess
import time

import pytest

from vozi import output
from vozi.config import Config


def test_parse_keys():
    assert output.parse_keys("shift+insert") == [42, 110]
    assert output.parse_keys("ctrl+v") == [29, 47]
    with pytest.raises(ValueError):
        output.parse_keys("ctrl+unknown")


def test_deliver_pastes_and_restores_clipboard(monkeypatch):
    copied = []

    class FakeKb:
        def __init__(self):
            self.pressed = []

        def press(self, codes):
            self.pressed.append(codes)

        def close(self):
            pass

    monkeypatch.setattr(output, "VirtualKeyboard", FakeKb)
    monkeypatch.setattr(output, "PASTE_DELAY_S", 0.0)
    monkeypatch.setattr(output, "CLIPBOARD_RESTORE_DELAY_S", 0.01)
    monkeypatch.setattr(output, "copy", lambda text, primary=False, mime="text/plain;charset=utf-8": copied.append((text, primary, mime)))

    def fake_run(cmd, **kwargs):
        if cmd == ["wl-paste", "--list-types"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="text/plain;charset=utf-8\n")
        if cmd[:3] == ["wl-paste", "--no-newline", "--type"]:
            if len(copied) == 0:
                return subprocess.CompletedProcess(cmd, 0, stdout=b"previo")
            return subprocess.CompletedProcess(cmd, 0, stdout=b"hola ")
        raise AssertionError(cmd)

    monkeypatch.setattr(output.subprocess, "run", fake_run)

    out = output.Output(Config(paste=True, paste_keys="shift+insert", restore_clipboard=True))
    assert out.deliver("hola") is True
    assert copied[0] == ("hola ", True, "text/plain;charset=utf-8")
    assert out.keyboard.pressed == [[42, 110]]

    time.sleep(0.05)
    assert copied[-1] == (b"previo", False, "text/plain;charset=utf-8")


def test_restore_skips_when_clipboard_changed(monkeypatch):
    copied = []
    monkeypatch.setattr(output, "CLIPBOARD_RESTORE_DELAY_S", 0.0)
    monkeypatch.setattr(output, "copy", lambda text, primary=False, mime="text/plain;charset=utf-8": copied.append(text))
    monkeypatch.setattr(
        output.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, stdout=b"usuario copio otra cosa"),
    )

    output._restore_clipboard(("text/plain;charset=utf-8", b"previo"), "hola ")
    assert copied == []


def test_copy_runs_targets_sequentially(monkeypatch):
    events = []

    class FakeStdin:
        def write(self, data):
            events.append(("write", data))

        def close(self):
            events.append(("close",))

    class FakePopen:
        def __init__(self, cmd, **kwargs):
            self.cmd = cmd
            self.stdin = FakeStdin()
            events.append(("start", "--primary" in cmd))

        def wait(self, timeout=None):
            events.append(("wait", "--primary" in self.cmd))
            return 0

    monkeypatch.setattr(output.subprocess, "Popen", FakePopen)
    output.copy("hola", primary=True)
    assert events == [
        ("start", False),
        ("write", b"hola"),
        ("close",),
        ("wait", False),
        ("start", True),
        ("write", b"hola"),
        ("close",),
        ("wait", True),
    ]


def test_virtual_keyboard_registers_standard_keyboard_range(monkeypatch):
    keybits = []

    monkeypatch.setattr(output.os, "open", lambda *a, **kw: 99)
    monkeypatch.setattr(output.os, "close", lambda fd: None)

    def fake_ioctl(fd, req, arg=0):
        if req == output.UI_SET_KEYBIT:
            keybits.append(arg)

    monkeypatch.setattr(output.fcntl, "ioctl", fake_ioctl)
    kb = output.VirtualKeyboard()
    kb.close()
    assert set(range(1, 128)).issubset(set(keybits))
    assert set(output.KEY_CODES.values()).issubset(set(keybits))
