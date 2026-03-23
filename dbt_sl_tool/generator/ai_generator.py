"""AI-powered semantic model YAML generator using Claude."""

from __future__ import annotations

from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from rich.console import Console

from ..project.reader import DbtModel

SYSTEM_PROMPT = """\
You are a dbt semantic layer expert. Given a dbt model's SQL and column information, \
generate a complete and valid semantic model YAML definition following the MetricFlow specification.

Rules:
- Always include a primary entity (e.g., order_id -> type: primary)
- Use `type: time` for date/timestamp columns, with `type_params.time_granularity: day`
- Use `type: categorical` for string/boolean/enum dimensions
- Choose meaningful measures: `sum` for amounts, `count_distinct` for unique counts, \
`sum` with `expr: 1` for row counts
- Set `defaults.agg_time_dimension` to the name of the primary time dimension
- Include at least 2–4 metric definitions (simple type, plus ratio or derived if applicable)
- The `model` field must use `ref('model_name')` syntax

Return ONLY valid YAML — no explanation — inside ```yaml``` fences.\
"""

_FEWSHOT_EXAMPLE = """\
Example — orders fact table:

```yaml
semantic_models:
  - name: orders
    defaults:
      agg_time_dimension: order_date
    description: |
      Order fact table. Grain is one row per order.
    model: ref('fct_orders')
    entities:
      - name: order_id
        type: primary
      - name: customer
        expr: customer_id
        type: foreign
    dimensions:
      - name: order_date
        type: time
        type_params:
          time_granularity: day
      - name: status
        type: categorical
    measures:
      - name: order_total
        description: Total revenue from orders.
        agg: sum
        expr: amount
      - name: order_count
        expr: 1
        agg: sum
      - name: unique_customers
        agg: count_distinct
        expr: customer_id

metrics:
  - name: order_total
    description: Sum of all order revenue.
    type: simple
    label: Order Total
    type_params:
      measure:
        name: order_total
  - name: order_count
    description: Number of orders placed.
    type: simple
    label: Order Count
    type_params:
      measure:
        name: order_count
  - name: avg_order_value
    label: Average Order Value
    description: Average revenue per order.
    type: ratio
    type_params:
      numerator:
        name: order_total
      denominator:
        name: order_count
```\
"""


def generate_semantic_yaml(
    model: DbtModel,
    api_key: str,
    stream_console: "Console | None" = None,
) -> str:
    """Generate semantic model YAML for a dbt model using Claude.

    Streams output to `stream_console` if provided.
    Returns the validated YAML string.
    """
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)

    columns_section = ""
    if model.columns:
        col_lines = [
            f"  - {c.name} ({c.data_type or 'unknown'}): {c.description or '—'}"
            for c in model.columns
        ]
        columns_section = "\nDocumented columns:\n" + "\n".join(col_lines)

    sql_preview = (model.raw_sql[:4000] + "\n...(truncated)") if len(model.raw_sql) > 4000 else model.raw_sql

    user_msg = f"""{_FEWSHOT_EXAMPLE}

Now generate the semantic model YAML for this dbt model:

Model name: {model.name}
File path:  {model.file_path}
Description: {model.description or "(none)"}

SQL:
```sql
{sql_preview}
```
{columns_section}

Generate the complete `semantic_models` and `metrics` YAML. Return ONLY the YAML block."""

    full_response = ""

    if stream_console:
        with client.messages.stream(
            model="claude-sonnet-4-6",
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        ) as stream:
            for text in stream.text_stream:
                full_response += text
                stream_console.print(text, end="", markup=False)
        stream_console.print()
    else:
        msg = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        full_response = msg.content[0].text

    yaml_str = _extract_yaml(full_response)
    _validate_yaml(yaml_str, model.name)
    return yaml_str


def _extract_yaml(text: str) -> str:
    if "```yaml" in text:
        return text.split("```yaml")[1].split("```")[0].strip()
    if "```" in text:
        return text.split("```")[1].strip()
    return text.strip()


def _validate_yaml(yaml_str: str, model_name: str) -> None:
    try:
        data = yaml.safe_load(yaml_str)
    except yaml.YAMLError as e:
        raise ValueError(f"Generated YAML parse error: {e}")

    if not isinstance(data, dict):
        raise ValueError("Generated YAML must be a mapping at the top level")

    sms = data.get("semantic_models", [])
    if not sms:
        raise ValueError("Generated YAML missing 'semantic_models' key")

    for sm in sms:
        entities = sm.get("entities", [])
        if not entities:
            raise ValueError(f"Semantic model '{sm.get('name')}' has no entities")
        if not any(e.get("type") == "primary" for e in entities):
            raise ValueError(
                f"Semantic model '{sm.get('name')}' has no primary entity"
            )
