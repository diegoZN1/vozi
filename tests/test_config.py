import dataclasses

import pytest

from vozi import config


def test_config_roundtrip_and_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.toml")

    cfg = config.load()
    assert cfg.restore_clipboard is False

    config.write_default()
    config.set_value("beam_size", "5")
    config.set_value("restore_clipboard", "true")
    loaded = config.load()
    assert loaded.beam_size == 5
    assert loaded.restore_clipboard is True


@pytest.mark.parametrize(
    "kwargs",
    [
        {"paste_keys": "ctrl+bogus"},
        {"beam_size": 0},
        {"threads": -1},
        {"max_seconds": 0},
        {"unload_after_min": -2},
        {"compute_type": "invalid_quant"},
    ],
)
def test_config_validate_rejects_invalid(kwargs):
    cfg = dataclasses.replace(config.Config(), **kwargs)
    with pytest.raises(ValueError):
        config.validate(cfg)
