from vozi import install


def test_install_shortcuts_non_gnome_fallback(monkeypatch):
    monkeypatch.setattr(install.shutil, "which", lambda name: None)
    warnings = install.install_shortcuts({"toggle": "F8", "stop": "F9"})
    assert len(warnings) == 1
    assert "gsettings" in warnings[0]
    assert "toggle" in warnings[0]
    install.remove_shortcuts()  # no debe lanzar excepción


def test_setup_paste_quotes_paths(monkeypatch, tmp_path):
    captured = []
    monkeypatch.setattr(install, "UDEV_RULE", tmp_path / "70-vozi uinput.rules")
    monkeypatch.setattr(install, "_run_as_root", lambda script: captured.append(script))

    install.setup_paste()
    assert len(captured) == 1
    assert "'/tmp/" in captured[0] or "70-vozi uinput.rules'" in captured[0]
