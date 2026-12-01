from pathlib import Path

_VENDORED_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "easun_inverter" / "easunpy"
if _VENDORED_DIR.is_dir():
    __path__.append(str(_VENDORED_DIR))
