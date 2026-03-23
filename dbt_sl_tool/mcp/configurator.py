"""MCP server configuration — write ~/.dbt-mcp/.env and Claude Desktop JSON."""

from __future__ import annotations

import json
import os
from pathlib import Path

from ..config import Config


def get_claude_desktop_config_path() -> Path:
    candidates = [
        Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json",
        Path.home() / ".config" / "Claude" / "claude_desktop_config.json",
        Path(os.environ.get("APPDATA", "")) / "Claude" / "claude_desktop_config.json",
    ]
    for p in candidates:
        if p.parent.exists():
            return p
    return candidates[0]


def get_dbt_mcp_env_path() -> Path:
    return Path.home() / ".dbt-mcp" / ".env"


def write_dbt_mcp_env(config: Config) -> Path:
    """Write ~/.dbt-mcp/.env with dbt Cloud credentials."""
    env_path = get_dbt_mcp_env_path()
    env_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        f'DBT_HOST="{config.dbt_cloud_host}"',
        f'DBT_TOKEN="{config.dbt_cloud_token}"',
    ]
    if config.environment_id:
        lines.append(f'DBT_ENVIRONMENT_ID="{config.environment_id}"')
    if config.project_id:
        lines.append(f'DBT_PROJECT_ID="{config.project_id}"')
    if config.multicell_account_prefix:
        lines.append(f'DBT_MULTICELL_ACCOUNT_PREFIX="{config.multicell_account_prefix}"')

    env_path.write_text("\n".join(lines) + "\n")
    env_path.chmod(0o600)
    return env_path


def merge_into_claude_desktop_config(config: Config) -> tuple[Path, dict]:
    """Merge dbt MCP server entry into Claude Desktop config. Returns (path, merged_dict)."""
    config_path = get_claude_desktop_config_path()

    existing: dict = {}
    if config_path.exists():
        try:
            existing = json.loads(config_path.read_text())
        except (json.JSONDecodeError, OSError):
            pass

    env: dict = {
        "DBT_HOST": config.dbt_cloud_host,
        "DBT_TOKEN": config.dbt_cloud_token,
    }
    if config.environment_id:
        env["DBT_ENVIRONMENT_ID"] = str(config.environment_id)
    if config.project_id:
        env["DBT_PROJECT_ID"] = str(config.project_id)
    if config.multicell_account_prefix:
        env["DBT_MULTICELL_ACCOUNT_PREFIX"] = config.multicell_account_prefix

    existing.setdefault("mcpServers", {})["dbt"] = {
        "command": "uvx",
        "args": ["dbt-mcp"],
        "env": env,
    }

    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(existing, indent=2))
    return config_path, existing
