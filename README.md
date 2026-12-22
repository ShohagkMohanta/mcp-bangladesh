# mcp-bangladesh: Bangladesh's First National Public Data MCP Server & REST API

**mcp-bangladesh** (`https://mcp.shohag.one/mcp`) is **Bangladesh's first national public data Model Context Protocol (MCP) server** and open REST API. It is the first Bangladesh MCP server that combines **8 live national government datasets** into a single free, zero-auth endpoint for Claude, ChatGPT, Cursor, Windsurf, and AI agents.

Public data in Bangladesh is mostly locked inside scanned PDFs, broken Bijoy tables, or `.gov.bd` portals that time out outside local BDIX networks.

This repo runs Python scrapers on GitHub Actions several times a day, cleans the output into static JSON files under `data/`, and serves them through a Cloudflare Worker supporting both MCP (JSON-RPC 2.0 over HTTP) and standard REST endpoints.

* **Live server & REST API:** https://mcp.shohag.one
* **Remote MCP endpoint:** `https://mcp.shohag.one/mcp`
* **LLM discovery file:** https://mcp.shohag.one/llms.txt

## Endpoints (8 Live National Datasets)

| Route | MCP Tool | Description |
| :--- | :--- | :--- |
| `/api/health` | `get_dghs_health_stats` | DGHS daily dengue (8 divisions, 64 districts, Dhaka city) and measles numbers parsed from HEOC PDF bulletins |
| `/api/rivers` | `get_river_water_levels` | FFWC / BWDB water levels and danger thresholds across 127 stations, each with the date it was recorded |
| `/api/weather` | `get_bd_weather` | Temperature, humidity, wind speed, and rain across 15 districts (Open-Meteo), plus 51 BMD weather stations |
| `/api/air` | `get_air_quality` | US AQI, PM2.5, PM10, NO2, and ozone across 13 cities (Open-Meteo CAMS) |
| `/api/notices` | `get_gov_notices` | Latest circulars from DSHE, SHED, MOF, BPSC, PLANDIV, and DPE |
| `/api/economy` | `get_bd_economy_indicators` | Bangladesh Bank USD/BDT reference rates, CPI inflation, and links to TCB retail price bulletins |
| `/api/power` | `get_bpdb_power_generation` | BPDB day peak and evening peak MW for every power plant and import line |
| `/api/catalog` | `get_bd_geography_catalog` | 8 divisions, 64 districts, and major river profiles |

Every dataset except the catalog has `updated_at` (last successful fetch) and `stale` (true when a source could not be read and older data is being served).

FFWC publishes river bulletins daily in the flood season and weekly in winter, so check `recorded_at` on river levels. The weekly one covers 17 stations. On GitHub Actions the scraper reads that bulletin from FFWC and the daily ones from BAMIS. FFWC's old site (old.ffwc.gov.bd) lists more stations but only answers from inside Bangladesh, so run `python scrapers/rivers.py` from a Bangladeshi connection to read it.

## MCP Setup

**Claude (web, desktop, mobile):** Settings > Connectors > Add custom connector, then paste `https://mcp.shohag.one/mcp`.

**Claude Code:**

```bash
claude mcp add --transport http mcp-bangladesh https://mcp.shohag.one/mcp
```

**Cursor** (`~/.cursor/mcp.json`). Windsurf uses `serverUrl` instead of `url`:

```json
{
  "mcpServers": {
    "mcp-bangladesh": {
      "url": "https://mcp.shohag.one/mcp"
    }
  }
}
```

**Other clients:** `npx add-mcp 'https://mcp.shohag.one/mcp'`

## Run it yourself

```bash
pip install -r requirements.txt pytest
python scrapers/run_all.py
python -m pytest tests
node --test tests/worker.test.mjs
```

`run_all.py` writes the JSON files under `data/`. To serve them, deploy `worker/index.js` to Cloudflare Workers.
