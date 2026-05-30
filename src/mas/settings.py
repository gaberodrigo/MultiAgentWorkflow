"""Global settings: merges environment (.env) with config/settings.yaml."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv


def find_project_root(start: Path | None = None) -> Path:
    """Walk upward looking for a `config/` dir; fall back to cwd."""
    if os.environ.get("MAS_ROOT"):
        return Path(os.environ["MAS_ROOT"]).resolve()
    cur = (start or Path.cwd()).resolve()
    for candidate in [cur, *cur.parents]:
        if (candidate / "config" / "settings.yaml").exists():
            return candidate
    return cur


@dataclass
class Settings:
    root: Path
    db_path: Path
    artifacts_dir: Path
    config_dir: Path
    agents_dir: Path
    ollama_host: str
    openai_base_url: str | None
    openai_api_key: str | None
    log_level: str
    defaults: dict = field(default_factory=dict)
    limits: dict = field(default_factory=dict)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    root = find_project_root()
    load_dotenv(root / ".env")

    config_dir = root / "config"
    settings_file = config_dir / "settings.yaml"
    raw: dict = {}
    if settings_file.exists():
        raw = yaml.safe_load(settings_file.read_text()) or {}

    def env(key: str, default: str | None = None) -> str | None:
        val = os.environ.get(key)
        return val if val not in (None, "") else default

    db_path = Path(env("MAS_DB", raw.get("db_path", "data/mas.db")))
    if not db_path.is_absolute():
        db_path = root / db_path

    artifacts_dir = Path(env("MAS_ARTIFACTS_DIR", raw.get("artifacts_dir", "artifacts")))
    if not artifacts_dir.is_absolute():
        artifacts_dir = root / artifacts_dir

    return Settings(
        root=root,
        db_path=db_path,
        artifacts_dir=artifacts_dir,
        config_dir=config_dir,
        agents_dir=config_dir / "agents",
        ollama_host=env("OLLAMA_HOST", raw.get("ollama_host", "http://localhost:11434")),
        openai_base_url=env("OPENAI_BASE_URL", raw.get("openai_base_url")),
        openai_api_key=env("OPENAI_API_KEY", raw.get("openai_api_key")),
        log_level=env("MAS_LOG_LEVEL", raw.get("log_level", "info")),
        defaults=raw.get("defaults", {}),
        limits=raw.get("limits", {}),
    )
