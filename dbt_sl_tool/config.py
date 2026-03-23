"""Config storage and auto-detection from dbt Cloud credentials."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class Config:
    dbt_cloud_host: str = "cloud.getdbt.com"
    dbt_cloud_token: str = ""
    environment_id: int | None = None
    project_id: int | None = None
    anthropic_api_key: str = ""
    multicell_account_prefix: str | None = None

    @property
    def sl_host(self) -> str:
        if self.dbt_cloud_host.startswith("localhost"):
            return f"http://{self.dbt_cloud_host}"
        elif self.multicell_account_prefix:
            return f"https://{self.multicell_account_prefix}.semantic-layer.{self.dbt_cloud_host}"
        else:
            return f"https://semantic-layer.{self.dbt_cloud_host}"

    @property
    def is_complete(self) -> bool:
        return bool(self.dbt_cloud_token and self.environment_id and self.anthropic_api_key)

    @property
    def has_dbt_credentials(self) -> bool:
        return bool(self.dbt_cloud_token and self.environment_id)


CONFIG_PATH = Path.home() / ".dbt-sl-tool" / "config.json"


def load_config() -> Config:
    """Load config from disk, falling back to env vars, then defaults."""
    data: dict[str, Any] = {}

    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            pass

    # Env var overrides
    if os.environ.get("ANTHROPIC_API_KEY"):
        data["anthropic_api_key"] = os.environ["ANTHROPIC_API_KEY"]
    if os.environ.get("DBT_HOST"):
        data["dbt_cloud_host"] = os.environ["DBT_HOST"]
    if os.environ.get("DBT_TOKEN"):
        data["dbt_cloud_token"] = os.environ["DBT_TOKEN"]
    if os.environ.get("DBT_ENVIRONMENT_ID"):
        try:
            data["environment_id"] = int(os.environ["DBT_ENVIRONMENT_ID"])
        except ValueError:
            pass

    fields = Config.__dataclass_fields__
    return Config(**{k: v for k, v in data.items() if k in fields})


def save_config(config: Config) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(asdict(config), indent=2))
    CONFIG_PATH.chmod(0o600)


def load_dbt_cloud_yml() -> dict[str, Any]:
    """Auto-detect dbt Cloud credentials from ~/.dbt/dbt_cloud.yml."""
    dbt_yml = Path.home() / ".dbt" / "dbt_cloud.yml"
    if not dbt_yml.exists():
        return {}

    try:
        import yaml
        data = yaml.safe_load(dbt_yml.read_text()) or {}
    except Exception:
        return {}

    active_project_id = str(data.get("context", {}).get("active-project", ""))
    projects = data.get("projects", [])

    active = None
    for p in projects:
        if str(p.get("project-id", "")) == active_project_id:
            active = p
            break
    if not active and projects:
        active = projects[0]

    if not active:
        return {}

    result: dict[str, Any] = {
        "dbt_cloud_host": active.get("account-host", "cloud.getdbt.com"),
        "dbt_cloud_token": active.get("token-value", ""),
    }
    if active.get("project-id"):
        try:
            result["project_id"] = int(active["project-id"])
        except (ValueError, TypeError):
            pass
    return result
