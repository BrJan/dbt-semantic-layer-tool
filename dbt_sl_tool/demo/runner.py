"""Self-contained demo — no dbt Cloud connection required.

Demonstrates:
  1. Project scan (hardcoded jaffle_shop models)
  2. AI-powered semantic YAML generation (real Claude API call)
  3. Value illustration — why consistent metrics matter in an AI-first world
  4. Sample query results (canned data, no SL connection needed)
"""

from __future__ import annotations

import time

from rich import box
from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

console = Console()

# ── Embedded SQL for demo generation ─────────────────────────────────────────

_FCT_ORDERS_SQL = """\
{{
  config(
    materialized='table',
    tags=['marts', 'orders']
  )
}}

with orders as (
    select * from {{ ref('stg_orders') }}
),

order_items as (
    select
        order_id,
        sum(item_price) as subtotal,
        count(*) as item_count
    from {{ ref('stg_order_items') }}
    group by order_id
),

final as (
    select
        orders.order_id,
        orders.customer_id,
        orders.order_date,
        orders.status,
        order_items.subtotal,
        order_items.item_count,
        orders.subtotal * 1.08 as order_total,
        case
            when orders.status in ('completed', 'shipped', 'delivered') then true
            else false
        end as is_completed
    from orders
    left join order_items using (order_id)
)

select * from final
"""

_DIM_CUSTOMERS_SQL = """\
{{
  config(materialized='table', tags=['marts', 'customers'])
}}

with customers as (select * from {{ ref('stg_customers') }}),

orders_agg as (
    select
        customer_id,
        count(order_id)           as number_of_orders,
        sum(order_total)          as lifetime_value,
        min(order_date)           as first_order_date,
        max(order_date)           as most_recent_order_date
    from {{ ref('fct_orders') }}
    group by customer_id
),

final as (
    select
        c.customer_id,
        c.first_name,
        c.last_name,
        c.first_name || ' ' || c.last_name as full_name,
        coalesce(o.number_of_orders, 0)    as number_of_orders,
        coalesce(o.lifetime_value, 0)      as lifetime_value,
        o.first_order_date,
        o.most_recent_order_date
    from customers c
    left join orders_agg o using (customer_id)
)

select * from final
"""

# ── Canned demo data ─────────────────────────────────────────────────────────

_DEMO_MODELS = [
    {"name": "fct_orders",    "tier": "mart",    "has_sl": False, "columns": 9,  "sql": _FCT_ORDERS_SQL},
    {"name": "dim_customers", "tier": "mart",    "has_sl": False, "columns": 8,  "sql": _DIM_CUSTOMERS_SQL},
    {"name": "fct_order_items","tier": "mart",   "has_sl": False, "columns": 6,  "sql": ""},
    {"name": "stg_orders",    "tier": "staging", "has_sl": False, "columns": 5,  "sql": ""},
    {"name": "stg_customers", "tier": "staging", "has_sl": False, "columns": 4,  "sql": ""},
    {"name": "stg_order_items","tier": "staging","has_sl": False, "columns": 4,  "sql": ""},
]

_SAMPLE_QUERY_RESULTS = [
    {"metric_time__month": "2025-01", "order_total": "$842,341", "order_count": "1,204"},
    {"metric_time__month": "2025-02", "order_total": "$791,882", "order_count": "1,089"},
    {"metric_time__month": "2025-03", "order_total": "$913,447", "order_count": "1,312"},
]

# ── Helpers ───────────────────────────────────────────────────────────────────

def _header() -> None:
    console.print()
    console.print(Panel(
        "[bold cyan]dbt Semantic Layer Tool[/bold cyan]  [dim]v0.1.0[/dim]\n"
        "[dim]Guide · Generate · Query · Connect[/dim]",
        border_style="cyan",
        expand=False,
        padding=(0, 4),
    ))
    console.print()


def _phase_header(n: int, title: str) -> None:
    console.rule(f"[bold]Phase {n}: {title}[/bold]", style="dim")
    console.print()


def _scan_phase() -> None:
    _phase_header(1, "Scanning your dbt project")

    with console.status("[bold blue]Scanning jaffle_shop (demo project)...[/bold blue]"):
        time.sleep(0.8)

    table = Table(box=box.SIMPLE_HEAVY, show_header=True, header_style="bold")
    table.add_column("Model", style="cyan")
    table.add_column("Tier")
    table.add_column("Semantic Layer", style="yellow")
    table.add_column("Columns", justify="right", style="dim")

    mart_count = 0
    for m in _DEMO_MODELS:
        tier_label = "[green]mart[/green]" if m["tier"] == "mart" else "[dim]staging[/dim]"
        sl_label = "[green]✓ Defined[/green]" if m["has_sl"] else "[yellow]Missing[/yellow]"
        if m["tier"] == "staging":
            sl_label = "[dim]—[/dim]"
        if m["tier"] == "mart":
            mart_count += 1
        table.add_row(m["name"], tier_label, sl_label, str(m["columns"]) if m["columns"] else "—")

    console.print(table)
    console.print(
        f"  [bold]{len(_DEMO_MODELS)} models[/bold] found  ·  "
        f"[bold yellow]{mart_count} mart-tier[/bold yellow] models  ·  "
        f"[bold red]0 have Semantic Layer definitions[/bold red]"
    )
    console.print()


def _generate_phase(api_key: str, use_ai: bool) -> str:
    """Returns the generated (or canned) YAML string."""
    _phase_header(2, "AI-powered Semantic Layer generation")

    console.print(
        "  Generating semantic YAML for [bold cyan]fct_orders[/bold cyan]  "
        "[dim](powered by claude-sonnet-4-6)[/dim]"
    )
    console.print()

    if not use_ai:
        yaml_str = _CANNED_YAML
        syntax = Syntax(yaml_str, "yaml", theme="monokai", line_numbers=False)
        console.print(Panel(syntax, title="[bold]Generated: fct_orders_semantic.yml[/bold]", border_style="green"))
        return yaml_str

    from ..project.reader import DbtModel
    from ..generator.ai_generator import generate_semantic_yaml

    model = DbtModel(
        name="fct_orders",
        unique_id="model.demo.fct_orders",
        raw_sql=_FCT_ORDERS_SQL,
        file_path="models/marts/fct_orders.sql",
        description="Order fact table. Grain is one row per order.",
    )

    console.print(Panel("", title="[bold]Generated: fct_orders_semantic.yml[/bold]", border_style="green", expand=True))
    console.print("[dim]Streaming output from Claude...[/dim]")
    console.print()

    try:
        # Stream directly to console
        yaml_str = generate_semantic_yaml(model, api_key=api_key, stream_console=console)
    except Exception as e:
        console.print(f"[yellow]AI generation failed ({e}), using example.[/yellow]")
        yaml_str = _CANNED_YAML

    console.print()
    syntax = Syntax(yaml_str, "yaml", theme="monokai", line_numbers=False)
    console.print(Panel(syntax, title="[bold]✓ fct_orders_semantic.yml[/bold]", border_style="green"))
    return yaml_str


def _value_phase() -> None:
    _phase_header(3, "Why the Semantic Layer matters in an AI-first world")

    without = Table(box=box.SIMPLE, show_header=True, header_style="bold red")
    without.add_column("Without Semantic Layer", style="red", min_width=42)
    without.add_row("Analyst A:")
    without.add_row("[dim]SELECT SUM(amount) FROM orders[/dim]")
    without.add_row("[bold red]→ $2.1M[/bold red]")
    without.add_row("")
    without.add_row("Analyst B:")
    without.add_row("[dim]SELECT SUM(subtotal) FROM order_items[/dim]")
    without.add_row("[bold red]→ $1.9M[/bold red]")
    without.add_row("")
    without.add_row("Analyst C:")
    without.add_row("[dim]SELECT SUM(order_total) FROM fct_orders[/dim]")
    without.add_row("[bold red]→ $2.3M[/bold red]")
    without.add_row("")
    without.add_row("AI Agent:")
    without.add_row("[bold red]→ ??? Which query is right?[/bold red]")

    with_ = Table(box=box.SIMPLE, show_header=True, header_style="bold green")
    with_.add_column("With Semantic Layer", style="green", min_width=42)
    with_.add_row("One canonical definition:")
    with_.add_row('[dim]order_total: agg: sum, expr: order_total[/dim]')
    with_.add_row("")
    with_.add_row("Any analyst, any tool:")
    with_.add_row("[dim]query: order_total[/dim]")
    with_.add_row("[bold green]→ $2.1M  ← always consistent[/bold green]")
    with_.add_row("")
    with_.add_row("AI Agent via Claude Code:")
    with_.add_row('[dim]"What was revenue last month?"[/dim]')
    with_.add_row("[bold green]→ $2.1M  ← same answer, every time[/bold green]")

    console.print(Columns([
        Panel(without, border_style="red"),
        Panel(with_, border_style="green"),
    ]))
    console.print()


def _query_demo_phase() -> None:
    _phase_header(4, "Querying your Semantic Layer in natural language")

    console.print('  [bold]Question:[/bold] [italic]"What was revenue by month last quarter?"[/italic]')
    console.print()
    console.print("  [dim]→ Translating to: metrics=[order_total, order_count], group_by=[metric_time__month][/dim]")
    console.print()

    with console.status("[dim]Querying Semantic Layer...[/dim]"):
        time.sleep(0.6)

    table = Table(box=box.SIMPLE_HEAVY, show_header=True, header_style="bold")
    table.add_column("Month", style="cyan")
    table.add_column("Revenue (order_total)", style="green", justify="right")
    table.add_column("Orders (order_count)", style="blue", justify="right")

    for row in _SAMPLE_QUERY_RESULTS:
        table.add_row(row["metric_time__month"], row["order_total"], row["order_count"])

    console.print(table)
    console.print(
        "  [dim]Same query, same numbers — whether you ask via Claude Code, "
        "Tableau, Metabase, or your own app.[/dim]"
    )
    console.print()


def _next_steps() -> None:
    console.rule("[bold]Ready to set this up in your project?[/bold]")
    console.print()
    console.print("  [bold cyan]1.[/bold cyan]  [cyan]dbt-sl-tool discover .[/cyan]         — scan your dbt project")
    console.print("  [bold cyan]2.[/bold cyan]  [cyan]dbt-sl-tool generate <model>[/cyan]   — generate YAML for a model")
    console.print("  [bold cyan]3.[/bold cyan]  [cyan]dbt-sl-tool connect[/cyan]             — configure dbt Cloud + AI tools")
    console.print("  [bold cyan]4.[/bold cyan]  [cyan]dbt-sl-tool ask \"your question\"[/cyan] — query your Semantic Layer")
    console.print()
    console.print("  [bold cyan]5.[/bold cyan]  [cyan]dbt-sl-tool setup .[/cyan]             — guided wizard for all of the above")
    console.print()


def run_demo(api_key: str | None = None, use_ai: bool = True) -> None:
    _header()
    _scan_phase()

    if use_ai and not api_key:
        import os
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")

    if use_ai and api_key:
        _generate_phase(api_key=api_key, use_ai=True)
    else:
        _generate_phase(api_key="", use_ai=False)

    _value_phase()
    _query_demo_phase()
    _next_steps()


# ── Canned YAML fallback (used when --no-ai or API key unavailable) ───────────

_CANNED_YAML = """\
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
      - name: is_completed
        type: categorical
    measures:
      - name: order_total
        description: Total revenue from each order.
        agg: sum
        expr: order_total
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
"""
