"""dbt Semantic Layer GraphQL client — adapted from dbt-mcp."""

from __future__ import annotations

import time
from typing import Any

import requests

from ..config import Config


class SemanticLayerClient:
    """Talks to the dbt Cloud Semantic Layer GraphQL API."""

    def __init__(self, config: Config):
        self.config = config
        self._host = self._resolve_host()
        self._url = f"{self._host}/api/graphql"
        self._headers = {
            "Authorization": f"Bearer {config.dbt_cloud_token}",
            "x-dbt-partner-source": "dbt-sl-tool",
        }
        self._params = {"environmentId": str(config.environment_id)}
        self._metrics_cache: list[dict] | None = None

    def _resolve_host(self) -> str:
        host = self.config.dbt_cloud_host
        if host.startswith("localhost"):
            return f"http://{host}"
        if self.config.multicell_account_prefix:
            return f"https://{self.config.multicell_account_prefix}.semantic-layer.{host}"
        return f"https://semantic-layer.{host}"

    def _gql(self, payload: dict[str, Any]) -> dict[str, Any]:
        resp = requests.post(
            self._url,
            headers=self._headers,
            params=self._params,
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def list_metrics(self) -> list[dict]:
        if self._metrics_cache is not None:
            return self._metrics_cache

        result = self._gql({
            "query": """
            {
              metrics {
                name
                type
                label
                description
              }
            }
            """
        })
        if "errors" in result:
            raise ValueError(f"GraphQL errors: {result['errors']}")

        self._metrics_cache = result["data"]["metrics"]
        return self._metrics_cache

    def get_dimensions(self, metrics: list[str]) -> list[dict]:
        result = self._gql({
            "query": """
            query GetDimensions($metrics: [MetricInput!]!) {
              dimensions(metrics: $metrics) {
                name
                type
                description
                label
                queryableGranularities
                queryableTimeGranularities
              }
            }
            """,
            "variables": {"metrics": [{"name": m} for m in metrics]},
        })
        if "errors" in result:
            raise ValueError(f"GraphQL errors: {result['errors']}")
        return result["data"]["dimensions"]

    def query_metrics(
        self,
        metrics: list[str],
        group_by: list[str] | None = None,
        time_grain: str | None = None,
        limit: int | None = None,
    ) -> str | dict:
        """Execute a metric query. Returns the JSON result dict or an error string."""
        metric_list = ", ".join(f'{{name: "{m}"}}' for m in metrics)

        group_by_section = ""
        if group_by:
            groups = []
            for dim in group_by:
                if dim == "metric_time" and time_grain:
                    groups.append(f'{{name: "{dim}", grain: {time_grain.upper()}}}')
                else:
                    groups.append(f'{{name: "{dim}"}}')
            group_by_section = f"groupBy: [{', '.join(groups)}]"

        limit_section = f"limit: {limit}" if limit else ""

        mutation = f"""
        mutation {{
          createQuery(
            environmentId: "{self.config.environment_id}"
            metrics: [{metric_list}]
            {group_by_section}
            {limit_section}
          ) {{
            queryId
          }}
        }}
        """

        create_resp = self._gql({"query": mutation})
        if "errors" in create_resp:
            return f"GraphQL error: {create_resp['errors']}"

        query_id = create_resp["data"]["createQuery"]["queryId"]

        # Poll for results
        for _ in range(60):
            poll_resp = self._gql({
                "query": f"""
                {{
                  query(environmentId: "{self.config.environment_id}", queryId: "{query_id}") {{
                    status
                    error
                    jsonResult(encoded: false)
                  }}
                }}
                """
            })
            if "errors" in poll_resp:
                return f"GraphQL error: {poll_resp['errors']}"

            q = poll_resp["data"]["query"]
            if q["status"] == "FAILED":
                return f"Query failed: {q['error']}"
            if q["status"] == "SUCCESSFUL":
                return q.get("jsonResult") or "No results."

            time.sleep(1)

        return "Query timed out. Try simplifying your query."

    def test_connection(self) -> bool:
        """Quick connection test — returns True if metrics are accessible."""
        try:
            metrics = self.list_metrics()
            return len(metrics) >= 0
        except Exception:
            return False


def build_client(config: Config) -> SemanticLayerClient:
    if not config.has_dbt_credentials:
        raise ValueError(
            "dbt Cloud credentials not configured. Run `dbt-sl-tool connect` first."
        )
    return SemanticLayerClient(config)
