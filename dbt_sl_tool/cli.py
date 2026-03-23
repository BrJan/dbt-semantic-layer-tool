"""dbt Semantic Layer Tool — CLI entry point."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import click
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from .config import Config, load_config, load_dbt_cloud_yml, save_config

console = Console()


# ─────────────────────────────────────────────────────────────────────────────
# CLI group
# ─────────────────────────────────────────────────────────────────────────────

@click.group()
@click.version_option(package_name="dbt-sl-tool")
def cli():
    """dbt Semantic Layer Tool — guided setup, AI generation, and NL querying.

    \b
    Quick start:
      dbt-sl-tool demo               — see what's possible (no setup needed)
      dbt-sl-tool setup .            — guided wizard for your dbt project
      dbt-sl-tool discover .         — scan a project for gaps
      dbt-sl-tool connect            — configure dbt Cloud + AI integrations
    """


# ─────────────────────────────────────────────────────────────────────────────
# demo
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.option("--no-ai", is_flag=True, default=False,
              help="Use pre-built example YAML instead of calling Claude.")
@click.option("--api-key", envvar="ANTHROPIC_API_KEY", default=None,
              help="Anthropic API key (or set ANTHROPIC_API_KEY env var).")
def demo(no_ai: bool, api_key: str | None):
    """Self-contained demo — no dbt Cloud connection required.

    \b
    Shows:
      1. Project scan (jaffle_shop sample)
      2. AI-generated semantic YAML (real Claude output)
      3. Why consistent metrics matter in an AI-first world
      4. Sample natural language query results
    """
    if not no_ai and not api_key:
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            # Try saved config
            cfg = load_config()
            api_key = cfg.anthropic_api_key or None

    if not no_ai and not api_key:
        console.print(
            "[yellow]No ANTHROPIC_API_KEY found — running demo with pre-built example.[/yellow]"
        )
        console.print("[dim]Set ANTHROPIC_API_KEY or use `dbt-sl-tool connect` to enable AI generation.[/dim]\n")
        no_ai = True

    from .demo.runner import run_demo
    run_demo(api_key=api_key, use_ai=not no_ai)


# ─────────────────────────────────────────────────────────────────────────────
# discover
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("project_dir", default=".", type=click.Path(exists=True))
@click.option("--fail-if-missing", is_flag=True, default=False,
              help="Exit with code 1 if any mart-tier models lack semantic definitions.")
def discover(project_dir: str, fail_if_missing: bool):
    """Scan a dbt project and show which models need Semantic Layer definitions.

    \b
    PROJECT_DIR is the root of your dbt project (default: current directory).

    \b
    Examples:
      dbt-sl-tool discover .
      dbt-sl-tool discover ~/projects/my_dbt_project
      dbt-sl-tool discover . --fail-if-missing   # for CI
    """
    from .project.reader import DbtProjectReader

    with console.status("[bold blue]Scanning dbt project...[/bold blue]"):
        reader = DbtProjectReader(project_dir)
        scan = reader.scan()

    if not scan.models:
        console.print(f"[yellow]No models found in {project_dir}[/yellow]")
        sys.exit(0)

    _print_scan_table(scan)

    candidates = scan.candidates
    if candidates:
        console.print(
            f"\n  [bold yellow]{len(candidates)} mart-tier model(s)[/bold yellow] "
            "are missing Semantic Layer definitions.\n"
        )
        console.print("  Next steps:")
        for m in candidates[:5]:
            console.print(f"    [cyan]dbt-sl-tool generate {m.name}[/cyan]")
        if len(candidates) > 5:
            console.print(f"    [dim]... and {len(candidates) - 5} more[/dim]")
        console.print(f"\n  Or run the setup wizard: [cyan]dbt-sl-tool setup {project_dir}[/cyan]")
        console.print()

        if fail_if_missing:
            sys.exit(1)
    else:
        console.print("\n  [green]All mart-tier models have Semantic Layer definitions![/green]\n")


def _print_scan_table(scan) -> None:
    source = "manifest.json" if scan.used_manifest else "SQL files"
    console.print(
        f"\n  Project: [bold cyan]{scan.project_name}[/bold cyan]  "
        f"([dim]{scan.project_dir}[/dim]  via {source})"
    )
    console.print()

    table = Table(box=box.SIMPLE_HEAVY, show_header=True, header_style="bold")
    table.add_column("Model", style="cyan")
    table.add_column("Tier")
    table.add_column("Semantic Layer")
    table.add_column("Columns", justify="right", style="dim")
    table.add_column("Suggested", justify="center")

    for m in sorted(scan.models, key=lambda x: (x.tier != "mart", x.name)):
        if m.tier == "mart":
            tier_label = "[bold]mart[/bold]"
            sl_label = "[green]✓ Defined[/green]" if m.has_semantic_definition else "[yellow]Missing[/yellow]"
            suggested = "[bold green]High[/bold green]" if not m.has_semantic_definition else "—"
        elif m.tier == "staging":
            tier_label = "[dim]staging[/dim]"
            sl_label = "[dim]—[/dim]"
            suggested = "[dim]Not recommended[/dim]"
        else:
            tier_label = "[dim]other[/dim]"
            sl_label = "[green]✓ Defined[/green]" if m.has_semantic_definition else "[dim]Optional[/dim]"
            suggested = "[dim]Low[/dim]" if not m.has_semantic_definition else "—"

        table.add_row(m.name, tier_label, sl_label, str(m.column_count) or "?", suggested)

    console.print(table)
    console.print(
        f"  [dim]{len(scan.models)} total models  ·  "
        f"{scan.semantic_model_count} with semantic definitions[/dim]"
    )


# ─────────────────────────────────────────────────────────────────────────────
# generate
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("model_name")
@click.option("--project-dir", "-p", default=".", type=click.Path(exists=True),
              help="Root of the dbt project (default: current directory).")
@click.option("--output", "-o", default=None, type=click.Path(),
              help="Write YAML to this file instead of prompting.")
@click.option("--stdout", is_flag=True, default=False,
              help="Print YAML to stdout only (no prompts, useful for piping).")
@click.option("--api-key", envvar="ANTHROPIC_API_KEY", default=None,
              help="Anthropic API key.")
def generate(model_name: str, project_dir: str, output: str | None, stdout: bool, api_key: str | None):
    """AI-generate a semantic model YAML for a specific dbt model.

    \b
    MODEL_NAME is the name of the dbt model (without .sql extension).

    \b
    Examples:
      dbt-sl-tool generate fct_orders
      dbt-sl-tool generate dim_customers --project-dir ~/my_project
      dbt-sl-tool generate fct_orders --stdout > models/semantic/fct_orders.yml
    """
    if not api_key:
        cfg = load_config()
        api_key = cfg.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY", "")

    if not api_key:
        console.print(
            "[red]Error:[/red] ANTHROPIC_API_KEY not set. "
            "Run `dbt-sl-tool connect` or set the environment variable."
        )
        sys.exit(1)

    from .project.reader import DbtProjectReader

    with console.status(f"[bold blue]Loading project...[/bold blue]"):
        reader = DbtProjectReader(project_dir)
        scan = reader.scan()

    model = next((m for m in scan.models if m.name == model_name), None)
    if not model:
        similar = [m.name for m in scan.models if model_name.lower() in m.name.lower()]
        console.print(f"[red]Model '{model_name}' not found.[/red]")
        if similar:
            console.print(f"  Did you mean: {', '.join(similar[:5])}?")
        sys.exit(1)

    if not stdout:
        console.print(
            f"\n  Generating semantic YAML for [bold cyan]{model.name}[/bold cyan]  "
            f"[dim](tier: {model.tier}, {model.column_count} columns)[/dim]\n"
        )
        console.print("[dim]Calling Claude...[/dim]\n")

    from .generator.ai_generator import generate_semantic_yaml

    try:
        yaml_str = generate_semantic_yaml(
            model,
            api_key=api_key,
            stream_console=None if stdout else console,
        )
    except ValueError as e:
        console.print(f"[red]Generation failed:[/red] {e}")
        sys.exit(1)

    if stdout:
        print(yaml_str)
        return

    # Show result
    console.print()
    syntax = Syntax(yaml_str, "yaml", theme="monokai", line_numbers=False)
    console.print(Panel(syntax, title=f"[bold]Generated: {model.name}_semantic.yml[/bold]", border_style="green"))

    # Determine output path
    if not output:
        # Suggest a path
        models_dir = Path(project_dir)
        for candidate in [
            models_dir / "models" / "semantic_models",
            models_dir / "models" / "metrics",
            models_dir / "models",
        ]:
            if candidate.exists():
                output = str(candidate / f"{model.name}_semantic.yml")
                break
        if not output:
            output = str(models_dir / "models" / f"{model.name}_semantic.yml")

    if click.confirm(f"\n  Write to [cyan]{output}[/cyan]?", default=True):
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(yaml_str)
        console.print(f"\n  [green]✓ Written to {output}[/green]")
        console.print(
            "\n  [dim]Next: run `dbt parse` to validate, then `dbt-sl-tool connect` "
            "to configure querying.[/dim]\n"
        )
    else:
        console.print("\n  [dim]YAML not written. You can copy it from above.[/dim]\n")


# ─────────────────────────────────────────────────────────────────────────────
# connect
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.option("--mcp/--no-mcp", default=True, show_default=True,
              help="Also configure the dbt MCP server (.env file).")
@click.option("--claude-desktop/--no-claude-desktop", default=True, show_default=True,
              help="Also merge into Claude Desktop config (claude_desktop_config.json).")
def connect(mcp: bool, claude_desktop: bool):
    """Configure dbt Cloud credentials and AI tool integrations.

    \b
    Reads from ~/.dbt/dbt_cloud.yml to auto-populate credentials.
    Saves config to ~/.dbt-sl-tool/config.json.
    Optionally writes ~/.dbt-mcp/.env and Claude Desktop config.
    """
    console.print()
    console.print(Panel(
        "[bold]dbt Semantic Layer — Connection Setup[/bold]",
        border_style="cyan",
        expand=False,
    ))
    console.print()

    # Start from existing config
    cfg = load_config()

    # Auto-detect from dbt_cloud.yml
    detected = load_dbt_cloud_yml()
    if detected:
        console.print("  [green]✓[/green] Detected credentials from [dim]~/.dbt/dbt_cloud.yml[/dim]")
        for k, v in detected.items():
            if k != "dbt_cloud_token":
                console.print(f"    {k}: [cyan]{v}[/cyan]")
            else:
                masked = str(v)[:8] + "..." if v else "(empty)"
                console.print(f"    {k}: [cyan]{masked}[/cyan]")
        console.print()

        # Apply detected values if config doesn't already have them
        for k, v in detected.items():
            if not getattr(cfg, k, None) and v:
                setattr(cfg, k, v)

    # Prompt for each field
    console.print("  [bold]dbt Cloud settings[/bold]")

    cfg.dbt_cloud_host = click.prompt(
        "  dbt Cloud host",
        default=cfg.dbt_cloud_host or "cloud.getdbt.com",
    )

    token_default = (cfg.dbt_cloud_token[:8] + "...") if cfg.dbt_cloud_token else ""
    new_token = click.prompt(
        "  dbt Cloud service token",
        default=token_default,
        hide_input=True,
    )
    if new_token and not new_token.endswith("..."):
        cfg.dbt_cloud_token = new_token

    env_id_str = click.prompt(
        "  dbt Cloud environment ID (production)",
        default=str(cfg.environment_id) if cfg.environment_id else "",
    )
    if env_id_str:
        try:
            cfg.environment_id = int(env_id_str)
        except ValueError:
            console.print("[yellow]  Invalid environment ID — skipped.[/yellow]")

    console.print()
    console.print("  [bold]AI settings[/bold]")

    new_anthropic_key = click.prompt(
        "  Anthropic API key",
        default="(keep existing)" if cfg.anthropic_api_key else "",
        hide_input=True,
    )
    if new_anthropic_key and new_anthropic_key != "(keep existing)":
        cfg.anthropic_api_key = new_anthropic_key

    # Test dbt Cloud connection
    console.print()
    if cfg.has_dbt_credentials:
        with console.status("[bold blue]Testing dbt Cloud Semantic Layer connection...[/bold blue]"):
            try:
                from .semantic_layer.client import SemanticLayerClient
                client = SemanticLayerClient(cfg)
                metrics = client.list_metrics()
                console.print(
                    f"  [green]✓[/green] dbt Cloud connected — "
                    f"[bold]{len(metrics)}[/bold] metrics available"
                )
            except Exception as e:
                console.print(f"  [yellow]⚠ dbt Cloud connection failed:[/yellow] {e}")
                console.print("  [dim]You can still use `generate` and `discover` without a live connection.[/dim]")
    else:
        console.print("  [yellow]⚠ Incomplete dbt Cloud credentials — skipping connection test.[/yellow]")

    # Test Anthropic connection
    if cfg.anthropic_api_key:
        with console.status("[bold blue]Testing Anthropic API...[/bold blue]"):
            try:
                import anthropic
                ac = anthropic.Anthropic(api_key=cfg.anthropic_api_key)
                ac.messages.create(
                    model="claude-haiku-4-5-20251001",
                    max_tokens=1,
                    messages=[{"role": "user", "content": "ping"}],
                )
                console.print("  [green]✓[/green] Anthropic API connected")
            except Exception as e:
                console.print(f"  [yellow]⚠ Anthropic API test failed:[/yellow] {e}")

    # Save config
    console.print()
    save_config(cfg)
    console.print(f"  [green]✓[/green] Config saved to [dim]~/.dbt-sl-tool/config.json[/dim]")

    # Write MCP env
    if mcp and cfg.has_dbt_credentials:
        from .mcp.configurator import write_dbt_mcp_env
        env_path = write_dbt_mcp_env(cfg)
        console.print(f"  [green]✓[/green] dbt MCP server config written to [dim]{env_path}[/dim]")

    # Write Claude Desktop config
    if claude_desktop and cfg.has_dbt_credentials:
        from .mcp.configurator import merge_into_claude_desktop_config
        config_path, _ = merge_into_claude_desktop_config(cfg)
        console.print(
            f"  [green]✓[/green] Claude Desktop config updated: [dim]{config_path}[/dim]"
        )
        console.print("  [dim]Restart Claude Desktop for changes to take effect.[/dim]")

    console.print()
    console.print(Panel(
        "[green]Setup complete![/green]\n\n"
        "Try:\n"
        "  [cyan]dbt-sl-tool ask \"What was revenue last month?\"[/cyan]\n"
        "  [cyan]dbt-sl-tool discover .[/cyan]",
        border_style="green",
        expand=False,
    ))
    console.print()


# ─────────────────────────────────────────────────────────────────────────────
# ask
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("question")
@click.option("--debug", is_flag=True, default=False,
              help="Show intermediate query plan from Claude.")
@click.option("--limit", default=20, show_default=True,
              help="Maximum result rows.")
def ask(question: str, debug: bool, limit: int):
    """Ask a natural language question against your dbt Semantic Layer.

    \b
    Requires `dbt-sl-tool connect` to be run first.

    \b
    Examples:
      dbt-sl-tool ask "What was revenue last month?"
      dbt-sl-tool ask "Show me top 5 customers by lifetime spend"
      dbt-sl-tool ask "Revenue by product category this quarter"
    """
    cfg = load_config()

    if not cfg.has_dbt_credentials:
        console.print(
            "[red]Error:[/red] dbt Cloud not configured. Run `dbt-sl-tool connect` first."
        )
        sys.exit(1)

    if not cfg.anthropic_api_key:
        cfg.anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not cfg.anthropic_api_key:
            console.print(
                "[red]Error:[/red] ANTHROPIC_API_KEY not set. Run `dbt-sl-tool connect`."
            )
            sys.exit(1)

    from .semantic_layer.client import SemanticLayerClient

    with console.status("[bold blue]Connecting to Semantic Layer...[/bold blue]"):
        client = SemanticLayerClient(cfg)
        try:
            metrics = client.list_metrics()
        except Exception as e:
            console.print(f"[red]Failed to connect to Semantic Layer:[/red] {e}")
            sys.exit(1)

    # Build context for Claude
    metrics_context = "\n".join(
        f"- {m['name']}: {m.get('description', '')} (type: {m.get('type', '')})"
        for m in metrics
    )

    # For the first metric, also fetch dimensions
    sample_dims: list[dict] = []
    if metrics:
        try:
            sample_dims = client.get_dimensions([metrics[0]["name"]])
        except Exception:
            pass

    dims_context = "\n".join(
        f"- {d['name']}: {d.get('description', '')} (type: {d.get('type', '')})"
        for d in sample_dims
    )

    import anthropic
    ac = anthropic.Anthropic(api_key=cfg.anthropic_api_key)

    plan_prompt = f"""You are a dbt Semantic Layer query planner.

Available metrics:
{metrics_context}

Sample dimensions (from first metric):
{dims_context}

User question: "{question}"

Respond with ONLY a JSON object with this structure:
{{
  "metrics": ["metric_name_1", "metric_name_2"],
  "group_by": ["dimension_name_1"],
  "time_grain": "DAY|WEEK|MONTH|QUARTER|YEAR|null",
  "limit": {limit},
  "explanation": "brief explanation of the query plan"
}}

Pick the most relevant metrics and dimensions. Use "metric_time" as a dimension name for time grouping.
Return ONLY the JSON object, no other text."""

    with console.status("[bold blue]Planning query with Claude...[/bold blue]"):
        plan_msg = ac.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=512,
            messages=[{"role": "user", "content": plan_prompt}],
        )

    plan_text = plan_msg.content[0].text.strip()

    # Extract JSON
    if "```json" in plan_text:
        plan_text = plan_text.split("```json")[1].split("```")[0].strip()
    elif "```" in plan_text:
        plan_text = plan_text.split("```")[1].strip()

    try:
        plan = json.loads(plan_text)
    except json.JSONDecodeError as e:
        console.print(f"[red]Failed to parse query plan:[/red] {e}")
        console.print(f"[dim]Raw response: {plan_text}[/dim]")
        sys.exit(1)

    if debug:
        console.print(f"\n[dim]Query plan:[/dim] {json.dumps(plan, indent=2)}\n")
    else:
        console.print(
            f"\n  [dim]→ metrics: {plan.get('metrics', [])}  |  "
            f"group_by: {plan.get('group_by', [])}  |  "
            f"grain: {plan.get('time_grain')}[/dim]"
        )
        if plan.get("explanation"):
            console.print(f"  [dim]{plan['explanation']}[/dim]")
    console.print()

    with console.status("[bold blue]Querying Semantic Layer...[/bold blue]"):
        raw_result = client.query_metrics(
            metrics=plan.get("metrics", []),
            group_by=plan.get("group_by") or None,
            time_grain=plan.get("time_grain") if plan.get("time_grain") != "null" else None,
            limit=plan.get("limit", limit),
        )

    if isinstance(raw_result, str) and raw_result.startswith(("Error", "Query failed", "GraphQL")):
        console.print(f"[red]{raw_result}[/red]")
        sys.exit(1)

    # Parse and display results
    try:
        if isinstance(raw_result, str):
            result_data = json.loads(raw_result)
        else:
            result_data = raw_result

        rows = result_data if isinstance(result_data, list) else result_data.get("data", [])

        if not rows:
            console.print("[yellow]No results returned.[/yellow]")
            return

        # Build table
        columns = list(rows[0].keys()) if rows else []
        table = Table(box=box.SIMPLE_HEAVY, show_header=True, header_style="bold")
        for col in columns:
            table.add_column(col, style="cyan" if "metric" in col.lower() or any(
                col == m["name"] for m in metrics) else "")

        for row in rows:
            table.add_row(*[str(row.get(c, "")) for c in columns])

        console.print(table)
        console.print(f"  [dim]{len(rows)} row(s) returned[/dim]\n")

    except Exception as e:
        # Fallback: just print raw
        console.print(f"[dim]Raw result:[/dim]\n{raw_result}")


# ─────────────────────────────────────────────────────────────────────────────
# setup (wizard)
# ─────────────────────────────────────────────────────────────────────────────

@cli.command()
@click.argument("project_dir", default=".", type=click.Path(exists=True))
@click.option("--api-key", envvar="ANTHROPIC_API_KEY", default=None,
              help="Anthropic API key.")
def setup(project_dir: str, api_key: str | None):
    """Interactive wizard: scan project → generate YAML → configure integrations.

    \b
    PROJECT_DIR is the root of your dbt project (default: current directory).

    \b
    This is the recommended starting point for new users.
    """
    console.print()
    console.print(Panel(
        "[bold cyan]dbt Semantic Layer Setup Wizard[/bold cyan]\n"
        "[dim]Scan · Generate · Validate · Connect[/dim]",
        border_style="cyan",
        expand=False,
        padding=(0, 4),
    ))
    console.print()

    cfg = load_config()
    if not api_key:
        api_key = cfg.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY", "")

    # Step 1: Scan
    console.rule("[bold]Step 1 of 4: Scan project[/bold]")
    console.print()

    from .project.reader import DbtProjectReader

    with console.status("[bold blue]Scanning dbt project...[/bold blue]"):
        reader = DbtProjectReader(project_dir)
        scan = reader.scan()

    _print_scan_table(scan)

    candidates = scan.candidates
    if not candidates:
        console.print("\n  [green]All mart-tier models already have semantic definitions.[/green]")
        if not click.confirm("\n  Proceed to connection setup?", default=True):
            return
        ctx = click.get_current_context()
        ctx.invoke(connect)
        return

    console.print(
        f"\n  Found [bold yellow]{len(candidates)}[/bold yellow] mart-tier model(s) "
        "without Semantic Layer definitions.\n"
    )

    # Step 2: Generate
    console.rule("[bold]Step 2 of 4: Generate semantic YAML[/bold]")
    console.print()

    if not api_key:
        console.print(
            "  [yellow]No ANTHROPIC_API_KEY found.[/yellow] "
            "AI generation requires an API key.\n"
        )
        api_key_input = click.prompt(
            "  Enter Anthropic API key (or press Enter to skip AI generation)",
            default="",
            hide_input=True,
        )
        if api_key_input:
            api_key = api_key_input
            cfg.anthropic_api_key = api_key

    generated_files: list[str] = []
    skipped: list[str] = []

    for model in candidates:
        console.print(f"  Model: [bold cyan]{model.name}[/bold cyan]  ({model.tier}, {model.column_count} cols)")

        if not click.confirm(f"  Generate semantic YAML for {model.name}?", default=True):
            skipped.append(model.name)
            continue

        if not api_key:
            console.print("  [yellow]Skipping — no API key.[/yellow]")
            skipped.append(model.name)
            continue

        from .generator.ai_generator import generate_semantic_yaml

        console.print()
        try:
            yaml_str = generate_semantic_yaml(model, api_key=api_key, stream_console=console)
        except Exception as e:
            console.print(f"\n  [red]Generation failed:[/red] {e}")
            skipped.append(model.name)
            continue

        console.print()

        # Choose output path
        models_dir = Path(project_dir)
        for candidate_dir in [
            models_dir / "models" / "semantic_models",
            models_dir / "models" / "metrics",
            models_dir / "models",
        ]:
            if candidate_dir.exists():
                out_path = candidate_dir / f"{model.name}_semantic.yml"
                break
        else:
            out_path = models_dir / "models" / f"{model.name}_semantic.yml"

        out_path_str = click.prompt(
            "  Write to",
            default=str(out_path),
        )
        if out_path_str:
            p = Path(out_path_str)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(yaml_str)
            console.print(f"  [green]✓ Written to {p}[/green]\n")
            generated_files.append(str(p))

    # Step 3: Summary
    console.rule("[bold]Step 3 of 4: Summary[/bold]")
    console.print()
    console.print(f"  Generated: [green]{len(generated_files)} file(s)[/green]")
    if skipped:
        console.print(f"  Skipped:   [yellow]{len(skipped)} model(s)[/yellow]")
    if generated_files:
        console.print("\n  [dim]Run `dbt parse` to validate your semantic definitions.[/dim]")
    console.print()

    # Step 4: Connect
    console.rule("[bold]Step 4 of 4: Configure integrations[/bold]")
    console.print()

    if click.confirm("  Configure dbt Cloud connection and AI tool integrations?", default=True):
        ctx = click.get_current_context()
        ctx.invoke(connect)
    else:
        console.print(
            "\n  [dim]You can configure later with: [cyan]dbt-sl-tool connect[/cyan][/dim]\n"
        )

    console.print(Panel(
        "[green]Setup complete![/green]\n\n"
        "Your dbt Semantic Layer is ready. Try:\n"
        f"  [cyan]dbt-sl-tool ask \"What was revenue last month?\"[/cyan]",
        border_style="green",
        expand=False,
    ))
    console.print()
