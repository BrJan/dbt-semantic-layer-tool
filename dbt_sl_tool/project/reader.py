"""dbt project scanner — reads manifest.json or falls back to file scanning."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ModelColumn:
    name: str
    description: str = ""
    data_type: str = ""


@dataclass
class DbtModel:
    name: str
    unique_id: str
    raw_sql: str = ""
    file_path: str = ""
    columns: list[ModelColumn] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    description: str = ""
    tier: str = "other"  # mart | staging | other
    has_semantic_definition: bool = False

    @property
    def column_count(self) -> int:
        return len(self.columns)

    @property
    def is_sl_candidate(self) -> bool:
        return self.tier == "mart" and not self.has_semantic_definition


@dataclass
class ProjectScanResult:
    project_name: str
    project_dir: Path
    models: list[DbtModel] = field(default_factory=list)
    semantic_model_count: int = 0
    used_manifest: bool = False

    @property
    def mart_models(self) -> list[DbtModel]:
        return [m for m in self.models if m.tier == "mart"]

    @property
    def candidates(self) -> list[DbtModel]:
        return [m for m in self.models if m.is_sl_candidate]


def _detect_tier(name: str, file_path: str) -> str:
    path_lower = file_path.lower()
    name_lower = name.lower()
    if (
        any(x in path_lower for x in ("mart", "core", "reporting", "gold"))
        or name_lower.startswith(("fct_", "dim_"))
    ):
        return "mart"
    if any(x in path_lower for x in ("staging", "stg_")) or name_lower.startswith("stg_"):
        return "staging"
    return "other"


class DbtProjectReader:
    def __init__(self, project_dir: str | Path):
        self.project_dir = Path(project_dir).resolve()

    def get_project_name(self) -> str:
        config_path = self.project_dir / "dbt_project.yml"
        if config_path.exists():
            try:
                import yaml
                data = yaml.safe_load(config_path.read_text()) or {}
                return data.get("name", self.project_dir.name)
            except Exception:
                pass
        return self.project_dir.name

    def scan(self) -> ProjectScanResult:
        project_name = self.get_project_name()
        result = ProjectScanResult(project_name=project_name, project_dir=self.project_dir)

        manifest = self._load_manifest()
        if manifest:
            return self._scan_from_manifest(manifest, result)
        return self._scan_from_files(result)

    def _load_manifest(self) -> dict[str, Any] | None:
        for p in [
            self.project_dir / "target" / "manifest.json",
            self.project_dir / "manifest.json",
        ]:
            if p.exists():
                try:
                    with open(p) as f:
                        return json.load(f)
                except Exception:
                    pass
        return None

    def _scan_from_manifest(
        self, manifest: dict[str, Any], result: ProjectScanResult
    ) -> ProjectScanResult:
        result.used_manifest = True

        # Collect model names that have semantic definitions
        semantic_models = manifest.get("semantic_models", {})
        result.semantic_model_count = len(semantic_models)
        models_with_sl: set[str] = set()
        for sm in semantic_models.values():
            model_ref = sm.get("model", "")
            if "ref('" in model_ref:
                model_name = model_ref.split("ref('")[1].rstrip("')")
                models_with_sl.add(model_name)

        for uid, node in manifest.get("nodes", {}).items():
            if node.get("resource_type") != "model":
                continue

            columns = [
                ModelColumn(
                    name=col.get("name", col_name),
                    description=col.get("description", ""),
                    data_type=col.get("data_type", ""),
                )
                for col_name, col in node.get("columns", {}).items()
            ]

            name = node["name"]
            file_path = node.get("original_file_path", "")
            result.models.append(
                DbtModel(
                    name=name,
                    unique_id=uid,
                    raw_sql=node.get("raw_code", node.get("raw_sql", "")),
                    file_path=file_path,
                    columns=columns,
                    tags=node.get("tags", []),
                    description=node.get("description", ""),
                    tier=_detect_tier(name, file_path),
                    has_semantic_definition=name in models_with_sl,
                )
            )
        return result

    def _scan_from_files(self, result: ProjectScanResult) -> ProjectScanResult:
        """Fallback: scan .sql files directly when no manifest is available."""
        models_with_sl: set[str] = set()

        try:
            import yaml
            for yml_file in self.project_dir.rglob("*.yml"):
                if any(x in str(yml_file) for x in ("target/", "dbt_packages/")):
                    continue
                try:
                    data = yaml.safe_load(yml_file.read_text()) or {}
                    for sm in data.get("semantic_models", []):
                        model_ref = sm.get("model", "")
                        if "ref('" in model_ref:
                            model_name = model_ref.split("ref('")[1].rstrip("')")
                            models_with_sl.add(model_name)
                        result.semantic_model_count += 1
                except Exception:
                    pass
        except ImportError:
            pass

        for sql_file in self.project_dir.rglob("*.sql"):
            if any(x in str(sql_file) for x in ("target/", "dbt_packages/")):
                continue
            name = sql_file.stem
            file_path = str(sql_file.relative_to(self.project_dir))
            result.models.append(
                DbtModel(
                    name=name,
                    unique_id=f"model.{result.project_name}.{name}",
                    raw_sql=sql_file.read_text(),
                    file_path=file_path,
                    tier=_detect_tier(name, file_path),
                    has_semantic_definition=name in models_with_sl,
                )
            )
        return result
