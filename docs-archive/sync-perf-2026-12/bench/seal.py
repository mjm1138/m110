"""Seal M110 at a throwaway root BEFORE anything else imports config-derived state.

Usage: import seal; seal.seal(root)  — sets M110_DATA_ROOT, SETTINGS_FILE,
APP_CONFIG_DIR, and blocks outbound network (Sesame / update check)."""
import os
import socket
from pathlib import Path


def seal(root: Path, settings: dict | None = None):
    root = Path(root)
    os.environ["M110_DATA_ROOT"] = str(root)
    from m110 import config
    cfgdir = root.parent / (root.name + "-appcfg")
    cfgdir.mkdir(parents=True, exist_ok=True)
    config.APP_CONFIG_DIR = cfgdir
    config.SETTINGS_FILE = cfgdir / "settings.json"
    if settings is not None and not config.SETTINGS_FILE.exists():
        import json
        config.SETTINGS_FILE.write_text(json.dumps(settings))
    config._apply(root)
    assert "Documents/M110" not in str(config.DATA_ROOT).replace("M110-bench", "")
    assert str(config.SETTINGS_FILE).startswith(str(cfgdir))

    def _no_net(*a, **k):
        raise OSError("network blocked in bench")
    socket.create_connection = _no_net
    socket.socket.connect = _no_net
    return config
