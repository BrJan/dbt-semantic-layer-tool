# dbt Semantic Layer Tool

A CLI that guides dbt users through Semantic Layer adoption — AI-powered YAML generation, natural language querying, and one-command MCP server setup.

## Why this exists

The dbt Semantic Layer solves a critical problem in an AI-first world: **metric consistency**. Without it, every analyst, every BI tool, and every AI agent writes their own SQL definition of "revenue" — and they all get different numbers. With a Semantic Layer, one canonical definition is shared everywhere.

The fastest path to querying your Semantic Layer is through the **dbt MCP server**, which lets AI tools like Claude Code query your metrics directly in natural language — no BI tool required. This tool is designed to get you there in minutes.

## Quick start

```bash
pip install dbt-sl-tool

# See what's possible — no setup needed
dbt-sl-tool demo

# Then set up your own project
dbt-sl-tool setup .
```

## Commands

### `demo`
A self-contained 4-phase walkthrough. No dbt Cloud connection required.

```bash
dbt-sl-tool demo            # AI-powered (requires ANTHROPIC_API_KEY)
dbt-sl-tool demo --no-ai   # Offline mode with pre-built example
```

Shows: project scan → live AI YAML generation → why consistent metrics matter → sample NL query results.

---

### `discover`
Scan a dbt project and surface which mart-tier models are missing Semantic Layer definitions.

```bash
dbt-sl-tool discover .
dbt-sl-tool discover ~/projects/my_dbt_project
dbt-sl-tool discover . --fail-if-missing   # exit 1 if gaps found (CI use)
```

Works from `target/manifest.json` if available, falls back to scanning `.sql` files directly.

---

### `generate`
AI-generate a complete `semantic_models` + `metrics` YAML for a specific dbt model.

```bash
dbt-sl-tool generate fct_orders
dbt-sl-tool generate dim_customers --project-dir ~/my_project
dbt-sl-tool generate fct_orders --stdout > models/semantic/fct_orders.yml
```

Reads the model's SQL and column definitions from your project, sends them to Claude, and produces production-ready YAML with entities, dimensions, measures, and metrics.

---

### `connect`
Configure dbt Cloud credentials and wire up the **dbt MCP server** for AI tool integration.

```bash
dbt-sl-tool connect
```

- Auto-detects credentials from `~/.dbt/dbt_cloud.yml`
- Tests your Semantic Layer connection
- Writes `~/.dbt-mcp/.env` so the dbt MCP server picks up your credentials
- Merges the dbt MCP server entry into your Claude Desktop `claude_desktop_config.json`

Once connected, any MCP-enabled AI tool (Claude Code, Claude Desktop, Cursor) can query your Semantic Layer directly — no BI tool needed.

---

### `ask`
Query your Semantic Layer in natural language.

```bash
dbt-sl-tool ask "What was revenue last month?"
dbt-sl-tool ask "Show me top 5 customers by lifetime spend"
dbt-sl-tool ask "Revenue by product category this quarter" --debug
```

Claude translates your question into a metric + dimension query, executes it against the dbt Cloud Semantic Layer GraphQL API, and returns a formatted table.

Requires `dbt-sl-tool connect` to be run first.

---

### `setup`
Full guided wizard — combines all of the above in one flow.

```bash
dbt-sl-tool setup .
dbt-sl-tool setup ~/projects/my_dbt_project
```

Walks through: scan → generate YAML for each mart model → configure dbt Cloud + MCP.

---

## Recommended integration: dbt MCP server

Rather than connecting a BI tool to your Semantic Layer, the recommended path for AI-powered workflows is the **dbt MCP server**. It exposes your metrics directly to any MCP-compatible AI assistant.

`dbt-sl-tool connect` handles the full setup automatically:

1. Writes your credentials to `~/.dbt-mcp/.env`
2. Registers the dbt MCP server in Claude Desktop's config

After that, in Claude Code or Claude Desktop you can ask questions like:

> *"What were the top 10 customers by revenue last quarter?"*
> *"Show me month-over-month order growth for 2025."*
> *"Which product categories have declining average order value?"*

...and get answers sourced from the same canonical metric definitions used across your entire organization.

To install the dbt MCP server separately:

```bash
pip install dbt-mcp
# or
uvx dbt-mcp
```

---

## Configuration

Credentials are stored at `~/.dbt-sl-tool/config.json` (permissions: `0600`).

You can also use environment variables:

| Variable | Description |
|---|---|
| `ANTHROPIC_API_KEY` | Required for `generate`, `ask`, and AI-powered `demo` |
| `DBT_HOST` | dbt Cloud host (e.g. `cloud.getdbt.com`) |
| `DBT_TOKEN` | dbt Cloud service token |
| `DBT_ENVIRONMENT_ID` | dbt Cloud production environment ID |

---

## Requirements

- Python 3.11+
- `anthropic`, `click`, `rich`, `pyyaml`, `requests`
- dbt Cloud account with Semantic Layer enabled (for `connect` and `ask`)
- Anthropic API key (for `generate`, `demo`, `ask`)
