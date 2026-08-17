"""Load / save joblib model artifacts. Missing files → callers use statistical fallbacks."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"


@lru_cache(maxsize=32)
def load_model(name: str):
    path = ARTIFACT_DIR / f"{name}.joblib"
    if not path.exists():
        return None
    try:
        import joblib

        return joblib.load(path)
    except Exception:
        return None


def save_model(name: str, model) -> Path:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    path = ARTIFACT_DIR / f"{name}.joblib"
    import joblib

    joblib.dump(model, path)
    load_model.cache_clear()
    return path


def vector_from(values: dict, keys: list[str]) -> list[float]:
    return [float(values.get(k, 0.0) or 0.0) for k in keys]
