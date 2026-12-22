const REPO_RAW_BASE = "https://raw.githubusercontent.com/ShohagkMohanta/mcp-bangladesh/main/data";
const CANONICAL_ORIGIN = "https://mcp.shohag.one";
const OG_IMAGE_URL = "https://shohag.one/wp-content/uploads/2026/11/mcp-bangladesh-cover.png?v=2";

const SERVER_INFO = { name: "mcp-bangladesh", version: "1.1.0" };
const NEW_VERSION = "2026-07-28";
const OLD_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];

const FILES = {
  health: "dengue_live.json",
  rivers: "rivers_live.json",
  weather: "weather_live.json",
  air: "air_quality.json",
  notices: "gov_notices.json",
  economy: "economy_live.json",
  power: "power_grid.json",
  catalog: "bd_catalog.json"
};

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, HEAD, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Accept, Authorization, MCP-Protocol-Version, Mcp-Method, Mcp-Name, Mcp-Session-Id, Last-Event-ID",
  "Access-Control-Max-Age": "86400"
};

const SPELLING_ALIASES = {
  "bogra": "bogura",
  "chittagong": "chattogram",
  "comilla": "cumilla",
  "barisal": "barishal",
  "jessore": "jashore",
  "chapai nawabganj": "chapainawabganj",
  "chapai-nawabganj": "chapainawabganj",
  "nawabganj": "chapainawabganj",
  "coxs bazar": "cox's bazar",
  "cox bazar": "cox's bazar",
  "coxsbazar": "cox's bazar",
  "maulvibazar": "moulvibazar",
  "bbaria": "brahmanbaria",
  "netrakona": "netrokona",
  "jhalokathi": "jhalokati",
  "khagrachari": "khagrachhari",
  "laxmipur": "lakshmipur",
  "serajganj": "sirajganj",
  "goalondo": "goalundo"
};

const ALIAS_NAMES = Object.keys(SPELLING_ALIASES).sort((a, b) => b.length - a.length);
const ALIAS_PATTERN = new RegExp(`(?<![a-z])(${ALIAS_NAMES.join("|")})(?![a-z])`, "g");
const FILLER_WORDS = /\b(division|district|zila|city|river|basin|station|power|plant)\b/g;

const PLANT_ALIASES = {
  "rampal": ["maitree"],
  "kaptai": ["karnaphuli hydro"],
  "bogura": ["bogra", "bagura"],
  "cumilla": ["comilla"],
  "chattogram": ["chittagong"],
  "feni": ["fani"],
  "patuakhali": ["potuakhali"],
  "bheramara": ["bherama"],
  "barapukuria": ["barupukuria"],
  "import": ["interconnector", "nepal", "adani"]
};

function normQuery(raw) {
  const q = (raw || "").toLowerCase().replace(/’/g, "'").replace(FILLER_WORDS, " ").replace(/\s+/g, " ").trim();
  return q.replace(ALIAS_PATTERN, name => SPELLING_ALIASES[name]);
}

function matches(q, ...fields) {
  return fields.some(f => normQuery(f).includes(q));
}

function foldName(text) {
  return (text || "").toLowerCase()
    .replace(/[^a-z0-9]/g, "")
    .replace(/y/g, "i")
    .replace(/h/g, "")
    .replace(/gonj/g, "ganj")
    .replace(/([a-z])\1+/g, "$1");
}

function findPlants(names, q) {
  const wanted = [q, ...(PLANT_ALIASES[q] || [])].map(foldName);
  return names.filter(n => wanted.some(w => foldName(n).includes(w)));
}

async function fetchDataset(key, env) {
  const base = (env && env.DATA_BASE_URL) ? env.DATA_BASE_URL : REPO_RAW_BASE;
  const url = `${base}/${FILES[key]}`;
  const headers = { "User-Agent": "mcp-bangladesh" };

  if (env && env.GITHUB_TOKEN && base === REPO_RAW_BASE) {
    headers["Authorization"] = `Bearer ${env.GITHUB_TOKEN}`;
  }

  const res = await fetch(url, {
    headers,
    cf: { cacheTtl: 900, cacheEverything: true }
  });

  if (!res.ok) {
    throw new Error(`upstream ${key} returned ${res.status}`);
  }
  return await res.json();
}

function freshness(data) {
  const out = { source: data.source || data.sources, updated_at: data.updated_at };
  if (data.stale) {
    out.stale = true;
    out.warning = `Part of this data is old because the last update failed (${data.error})`;
  }
  if (data.note) out.note = data.note;
  return out;
}

const TOOL_ANNOTATIONS = {
  readOnlyHint: true,
  destructiveHint: false,
  idempotentHint: true,
  openWorldHint: false
};

const TOOLS = [
  {
    name: "get_dghs_health_stats",
    description: "Retrieve Bangladesh DGHS dengue (8 divisions, 64 districts, Dhaka city) and measles (8 divisions) surveillance metrics parsed from official HEOC PDF bulletins. Use when asked about dengue cases, hospitalizations, deaths, or measles outbreaks in Bangladesh. Dhaka city is listed separately as dhaka_city and is not part of the Dhaka district row. Read-only, no authentication required. Returns report_date, 24h new cases/deaths, currently admitted patients, and cumulative totals. Always give the report_date.",
    annotations: TOOL_ANNOTATIONS,
    inputSchema: {
      type: "object",
      additionalProperties: false,
      properties: {
        location: {
          type: "string",
          description: "Optional division or district name filter (case-insensitive substring match; supports legacy spellings such as 'Bogra' or 'Chittagong'). Omit to return all 8 divisions and 64 districts."
        }
      }
    }
  },
  {
    name: "get_river_water_levels",
    description: "Retrieve the latest published water level, danger threshold, flood margin, and flood status for 127 Bangladesh river stations from FFWC/BWDB bulletins. Use for hydrology, flood monitoring, or river danger checks. For static river lengths and origins without water levels, use get_bd_geography_catalog instead. FFWC publishes daily in the flood season and less often in winter, so always give recorded_at. Returns station name, river, basin, district, water_level_m, danger_level_m, margin_m, and status (NORMAL, WARNING, ABOVE_DANGER). OLD_READING or NO_DATA means the river can't be judged from this data, so send the user to https://ffwc.gov.bd instead of calling it safe.",
    annotations: TOOL_ANNOTATIONS,
    inputSchema: {
      type: "object",
      additionalProperties: false,
      properties: {
        query: {
          type: "string",
          description: "Optional filter matching river name, monitoring station, basin (Brahmaputra, Ganges, Meghna, South Eastern Hill), or district. Omit to return the stations with the newest readings."
        }
      }
    }
  },
  {
    name: "get_bd_weather",
    description: "Retrieve current temperature, relative humidity, wind speed, and today's rain across 15 Bangladesh districts (Open-Meteo), plus official Bangladesh Meteorological Department (BMD) 24-hour rainfall, maximum, and minimum temperature from 51 weather stations. Use for meteorological conditions, rain, heat, or cold wave checks. For air pollution and PM2.5 readings, use get_air_quality instead. Read-only. Returns temp_c, humidity_pct, current_rain_mm, wind_kmh, today_max_c, today_min_c, today_rain_sum_mm, and bmd_stations with rain_24h_mm, max_c_yesterday, min_c_today.",
    annotations: TOOL_ANNOTATIONS,
    inputSchema: {
      type: "object",
      additionalProperties: false,
      properties: {
        district: {
          type: "string",
          description: "Optional district, division, or BMD station name (case-insensitive; supports legacy spellings like 'Bogra' or 'Comilla'). Omit to return all 15 districts and 51 BMD stations."
        }
      }
    }
  },
  {
    name: "get_air_quality",
    description: "Retrieve US AQI scores, health categories, PM2.5, PM10, NO2, and ozone concentrations across 13 Bangladeshi cities (CAMS model via Open-Meteo, not a ground monitor). Use for air pollution, smog, or particulate matter queries. For temperature and rainfall, use get_bd_weather instead. Read-only. Returns us_aqi, category (Good to Hazardous), pm2_5_ugm3, pm10_ugm3, no2_ugm3, and o3_ugm3.",
    annotations: TOOL_ANNOTATIONS,
    inputSchema: {
      type: "object",
      additionalProperties: false,
      properties: {
        city: {
          type: "string",
          description: "Optional city or division name filter (e.g. 'Dhaka', 'Narayanganj', 'Gazipur', 'Chattogram', 'Bogura'). Omit to return all 13 cities."
        }
      }
    }
  },
  {
    name: "get_gov_notices",
    description: "Search recent official circulars, press releases, and administrative notices from 6 Bangladesh ministries and directorates (DSHE, SHED, MOF, BPSC, PLANDIV, DPE). Use when tracking education ministry orders, BCS civil service circulars, or finance notifications. Read-only. Returns agency_code, Bengali/English notice title, published_date, and direct PDF/page URL.",
    annotations: TOOL_ANNOTATIONS,
    inputSchema: {
      type: "object",
      additionalProperties: false,
      properties: {
        agency: {
          type: "string",
          description: "Optional agency code ('DSHE', 'SHED', 'MOF', 'BPSC', 'PLANDIV', 'DPE') or title keyword filter. Omit to return the 4 newest notices of each agency."
        }
      }
    }
  },
  {
    name: "get_bd_economy_indicators",
    description: "Retrieve national macroeconomic indicators from Bangladesh Bank and the Trading Corporation of Bangladesh (TCB): interbank USD/BDT exchange rates (11 AM and 5 PM), point-to-point and 12-month average CPI inflation, and TCB Dhaka daily retail market price bulletin links (the prices are inside the linked PDFs). Use for currency exchange or inflation queries. Read-only, takes no parameters, and returns the complete national snapshot.",
    annotations: TOOL_ANNOTATIONS,
    inputSchema: {
      type: "object",
      additionalProperties: false,
      properties: {}
    }
  },
  {
    name: "get_bpdb_power_generation",
    description: "Retrieve daily electricity generation (installed/derated capacity MW, day-peak MW, and evening-peak MW) for every plant and import line in the Bangladesh Power Development Board (BPDB) daily report. Use for national grid load, power plant output, or energy sector queries. Read-only. Returns report_date (usually yesterday), national totals, and plant-level generation records.",
    annotations: TOOL_ANNOTATIONS,
    inputSchema: {
      type: "object",
      additionalProperties: false,
      properties: {
        plant: {
          type: "string",
          description: "Optional power plant name filter (e.g. 'Payra', 'Rampal', 'Ashuganj', 'Kaptai'), or 'import' for power from India and Nepal. Omit to return national totals and the 25 biggest producers."
        }
      }
    }
  },
  {
    name: "get_bd_geography_catalog",
    description: "Lookup static reference profiles for Bangladesh's 8 administrative divisions, 64 districts, and 15 major transboundary/internal rivers (including Bengali script names, length in km, origin, outfall, and districts traversed). Use for administrative hierarchy or river geography reference. For river water and flood danger levels, use get_river_water_levels instead. Read-only reference dataset.",
    annotations: TOOL_ANNOTATIONS,
    inputSchema: {
      type: "object",
      additionalProperties: false,
      properties: {
        search: {
          type: "string",
          description: "Optional district, division, or river name filter (supports legacy district spellings). Omit to return the full catalog of 8 divisions, 64 districts, and 15 river profiles."
        }
      }
    }
  }
];

class InvalidParams extends Error {}

function readQuery(tool, args) {
  const [key] = Object.keys(tool.inputSchema.properties);
  const extra = Object.keys(args).find(k => k !== key);
  if (extra) throw new Error(`unknown argument "${extra}"${key ? `, use "${key}"` : ""}`);
  const value = args[key] ?? "";
  if (typeof value !== "string") throw new Error(`"${key}" must be a string`);
  return value.trim();
}

async function callTool(name, args, env) {
  const tool = TOOLS.find(t => t.name === name);
  if (!tool) throw new InvalidParams(`Unknown tool: ${name}`);
  const raw = readQuery(tool, args);
  const q = normQuery(raw);
  const nothingFound = (...lists) => lists.some(l => l.length) ? {} : { message: `no match for "${raw}"` };

  if (name === "get_dghs_health_stats") {
    const data = await fetchDataset("health", env);
    const dengue = data.dengue || {};
    const measles = data.measles || {};
    const divisions = (dengue.divisions || []).filter(d => matches(q, d.division));
    const districts = (dengue.districts || []).filter(d => matches(q, d.district, d.division));
    const measlesDivisions = (measles.divisions || []).filter(d => matches(q, d.division));
    return {
      ...freshness(data),
      ...nothingFound(divisions, districts, measlesDivisions),
      dengue: {
        report_date: dengue.report_date,
        pdf_url: dengue.pdf_url,
        divisions,
        dhaka_city: "dhaka".includes(q) ? dengue.dhaka_city : undefined,
        districts_report_date: dengue.districts_report_date,
        districts
      },
      measles: { report_date: measles.report_date, pdf_url: measles.pdf_url, divisions: measlesDivisions }
    };
  }

  if (name === "get_river_water_levels") {
    const data = await fetchDataset("rivers", env);
    const all = data.stations || [];
    const current = all.filter(s => !["OLD_READING", "NO_DATA"].includes(s.status));
    const newest = current.length ? current : all.filter(s => s.recorded_at === data.latest_reading);
    const list = q ? all.filter(s => matches(q, s.river, s.station, s.district, s.basin)) : newest;
    return {
      ...freshness(data),
      ...(q ? nothingFound(list) : {}),
      live_page: data.live_page,
      latest_reading: data.latest_reading,
      total_stations: all.length,
      count: list.length,
      stations: list
    };
  }

  if (name === "get_bd_weather") {
    const data = await fetchDataset("weather", env);
    const districts = (data.districts || []).filter(d => matches(q, d.district, d.division));
    const stations = (data.bmd_stations || []).filter(s => matches(q, s.station, s.district, s.division));
    return {
      ...freshness(data),
      ...nothingFound(districts, stations),
      observed_at: data.observed_at,
      districts,
      bmd_report_date: data.bmd_report_date,
      bmd_stations: stations
    };
  }

  if (name === "get_air_quality") {
    const data = await fetchDataset("air", env);
    const cities = (data.cities || []).filter(c => matches(q, c.city, c.division));
    return { ...freshness(data), ...nothingFound(cities), observed_at: data.observed_at, cities };
  }

  if (name === "get_gov_notices") {
    const data = await fetchDataset("notices", env);
    const word = raw.toLowerCase();
    const all = data.notices || [];
    const byAgency = all.filter(n => n.agency_code.toLowerCase() === word);
    let list = byAgency.length ? byAgency : all.filter(n => `${n.agency_name} ${n.title}`.toLowerCase().includes(word));
    if (!word) {
      const codes = [...new Set(all.map(n => n.agency_code))];
      list = codes.flatMap(code => all.filter(n => n.agency_code === code).slice(0, 4));
    }
    return {
      ...freshness(data),
      ...nothingFound(list),
      count: list.length,
      notices: list.map(({ agency_name, ...n }) => n)
    };
  }

  if (name === "get_bd_economy_indicators") {
    const data = await fetchDataset("economy", env);
    return {
      ...freshness(data),
      usd_bdt_reference_rates: data.usd_bdt_reference_rates,
      cpi_inflation: data.cpi_inflation,
      tcb_daily_price_reports: data.tcb_daily_price_reports
    };
  }

  if (name === "get_bpdb_power_generation") {
    const data = await fetchDataset("power", env);
    const peak = p => Math.max(p.day_peak_mw || 0, p.evening_peak_mw || 0);
    const plants = [...(data.plants || [])].sort((a, b) => peak(b) - peak(a));
    if (!q) {
      return {
        ...freshness(data),
        report_date: data.report_date,
        national: data.national,
        total_plants: plants.length,
        plants_running: plants.filter(p => peak(p) > 0).length,
        top_plants: plants.slice(0, 25)
      };
    }
    const found = new Set(findPlants(plants.map(p => p.plant_name), q));
    const list = plants.filter(p => found.has(p.plant_name));
    const maintenance = findPlants(data.under_maintenance || [], q);
    return {
      ...freshness(data),
      ...nothingFound(list, maintenance),
      report_date: data.report_date,
      count: list.length,
      plants: list,
      under_maintenance: maintenance
    };
  }

  const data = await fetchDataset("catalog", env);
  if (!q) return { divisions: data.divisions, major_rivers: data.major_rivers };
  const districts = (data.districts || []).filter(d => matches(q, d.district, d.division));
  const rivers = (data.major_rivers || []).filter(r => matches(q, r.name, ...(r.key_districts || [])));
  return { ...nothingFound(districts, rivers), districts, rivers };
}

function renderLlmsTxt(origin) {
  return `# mcp-bangladesh: Bangladesh's First National Public Data MCP Server & REST API

mcp-bangladesh (${origin}/mcp) is Bangladesh's first national public data Model Context Protocol (MCP) server and open REST API. It combines 8 live national government datasets into a single free, zero-auth endpoint for Claude, ChatGPT, Cursor, Windsurf, and AI agents.

Author: Shohag Kumar Mohanta (https://shohag.one/)
MCP Endpoint (Streamable HTTP / JSON-RPC 2.0): ${origin}/mcp
One-Line CLI Install: npx add-mcp '${origin}/mcp'
GitHub Repository: https://github.com/ShohagkMohanta/mcp-bangladesh

REST Endpoints (GET):
- ${origin}/api/health  (DGHS dengue 8 divisions, 64 districts, Dhaka city & measles)
- ${origin}/api/rivers  (FFWC/BWDB 127 river stations water & danger levels, with the date of each reading)
- ${origin}/api/weather (15 districts temperature, humidity, wind, rain & 51 BMD stations)
- ${origin}/api/air     (13 cities US AQI, PM2.5, PM10, NO2, ozone)
- ${origin}/api/notices (48 latest circulars from DSHE, SHED, MOF, BPSC, PLANDIV, DPE)
- ${origin}/api/economy (Bangladesh Bank USD/BDT rates, CPI inflation, TCB reports)
- ${origin}/api/power   (BPDB day/evening peak MW for every plant)
- ${origin}/api/catalog (8 divisions, 64 districts, major river profiles)

Every dataset except the catalog has updated_at (last successful fetch) and stale (true when a source could not be read).
`;
}

function renderRobotsTxt(origin) {
  return `User-agent: *
Allow: /

Sitemap: ${origin}/sitemap.xml
`;
}

function renderSitemapXml(origin) {
  return `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>${origin}/</loc><changefreq>hourly</changefreq><priority>1.0</priority></url>
  <url><loc>${origin}/llms.txt</loc><changefreq>daily</changefreq><priority>0.9</priority></url>
</urlset>`;
}

function indexPage(origin) {
  const schema = {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "WebSite",
        "@id": "https://mcp.shohag.one/#website",
        "url": `${origin}/`,
        "name": "mcp-bangladesh",
        "inLanguage": "en",
        "publisher": {
          "@id": "https://shohag.one/#person"
        },
        "author": {
          "@id": "https://shohag.one/#person"
        }
      },
      {
        "@type": [
          "SoftwareApplication",
          "WebAPI",
          "SoftwareSourceCode"
        ],
        "@id": "https://mcp.shohag.one/#api",
        "name": "mcp-bangladesh: Bangladesh's First National Public Data MCP Server",
        "alternateName": [
          "mcp-bangladesh",
          "Bangladesh National Public Data MCP Server & REST API",
          "Bangladesh MCP Server",
          "Bangladesh Public Data MCP Server",
          "Bangladesh First MCP Server"
        ],
        "url": `${origin}/`,
        "image": OG_IMAGE_URL,
        "datePublished": "2026-11-11T00:00:00+06:00",
        "dateModified": "2026-12-23T00:00:00+06:00",
        "documentation": `${origin}/llms.txt`,
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "All",
        "offers": { "@type": "Offer", "price": "0", "priceCurrency": "USD" },
        "author": {
          "@id": "https://shohag.one/#person"
        },
        "creator": {
          "@id": "https://shohag.one/#person"
        },
        "provider": {
          "@id": "https://shohag.one/#person"
        },
        "codeRepository": "https://github.com/ShohagkMohanta/mcp-bangladesh",
        "programmingLanguage": [
          "Python",
          "JavaScript"
        ],
        "description": "mcp-bangladesh is Bangladesh's first national public data Model Context Protocol (MCP) server and open REST API combining 8 live national government datasets into a free, zero-auth endpoint for Claude, ChatGPT, Cursor, Windsurf, and AI agents."
      },
      {
        "@type": "Person",
        "@id": "https://shohag.one/#person",
        "name": "Shohag Kumar Mohanta",
        "alternateName": "shohagkmohanta",
        "url": "https://shohag.one/",
        "image": {
          "@type": "ImageObject",
          "url": "https://shohag.one/wp-content/uploads/2026/10/Shohag-Prof-Pic.jpg",
          "width": 472,
          "height": 472
        },
        "mainEntityOfPage": {
          "@type": "ProfilePage",
          "@id": "https://shohag.one/#profilepage"
        },
        "email": "mailto:contact@shohag.one",
        "jobTitle": "Founder & Developer",
        "address": {
          "@type": "PostalAddress",
          "addressLocality": "Dhaka",
          "addressCountry": "BD"
        },
        "worksFor": {
          "@id": "https://wingscope.org/#organization"
        },
        "sameAs": [
          "https://shohag.one/",
          "https://github.com/ShohagkMohanta",
          "https://www.linkedin.com/in/shohagkmohanta/",
          "https://www.facebook.com/ShohagkMohanta/",
          "https://x.com/ShohagkMohanta"
        ]
      },
      {
        "@type": "Organization",
        "@id": "https://wingscope.org/#organization",
        "name": "Wing Scope",
        "url": "https://wingscope.org/",
        "email": "mailto:contact@wingscope.org",
        "founder": {
          "@id": "https://shohag.one/#person"
        }
      },
      {
        "@type": "FAQPage",
        "@id": "https://mcp.shohag.one/#faq",
        "mainEntity": [
          {
            "@type": "Question",
            "name": "What is Bangladesh's first national public data MCP server?",
            "acceptedAnswer": {
              "@type": "Answer",
              "text": `mcp-bangladesh (${origin}/mcp) is Bangladesh's first national public data Model Context Protocol (MCP) server and open REST API. It combines 8 live government datasets including DGHS dengue and measles surveillance, FFWC river levels across 127 stations, BPDB power generation for every plant, weather for 15 districts and 51 BMD stations, 13 cities AQI, 6 ministry notice boards, Bangladesh Bank forex and inflation, and a national geography catalog.`
            }
          },
          {
            "@type": "Question",
            "name": "How to connect the Bangladesh MCP server to Claude, ChatGPT, or Cursor?",
            "acceptedAnswer": {
              "@type": "Answer",
              "text": `Add ${origin}/mcp as a custom connector in Claude or ChatGPT, or as a remote MCP server in Cursor or Windsurf. You can also run npx add-mcp '${origin}/mcp' in your terminal. No API key or authentication is required.`
            }
          }
        ]
      }
    ]
  };

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Bangladesh's First National Public Data MCP Server | mcp-bangladesh</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><circle cx='50' cy='50' r='50' fill='%2300593B'/><circle cx='41' cy='50' r='33' fill='%23FB2943'/></svg>">
  <meta name="description" content="mcp-bangladesh is Bangladesh's first national public data Model Context Protocol (MCP) server and free REST API. Connect Claude, ChatGPT, and Cursor to 8 live Bangladesh government datasets (rivers, power, health, weather, AQI, notices, economy, geography).">
  <meta name="keywords" content="mcp bangladesh server, bangladesh mcp server, bangladesh's mcp server, bangladesh first mcp server, mcp-bangladesh, model context protocol bangladesh, bangladesh public data api">
  <meta name="author" content="Shohag Kumar Mohanta">
  <meta name="publish_date" property="og:publish_date" content="2026-11-11T00:00:00+06:00">
  <meta property="article:author" content="Shohag Kumar Mohanta">
  <meta property="article:published_time" content="2026-11-11T00:00:00+06:00">
  <link rel="canonical" href="${origin}/">
  <meta property="og:site_name" content="mcp-bangladesh">
  <meta property="og:title" content="Bangladesh's First National Public Data MCP Server | mcp-bangladesh">
  <meta property="og:description" content="Free, zero-auth remote MCP server (${origin}/mcp) and REST API combining 8 live Bangladesh government datasets for AI assistants and developers.">
  <meta property="og:url" content="${origin}/">
  <meta property="og:type" content="website">
  <meta property="og:image" content="${OG_IMAGE_URL}">
  <meta property="og:image:secure_url" content="${OG_IMAGE_URL}">
  <meta property="og:image:type" content="image/png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="mcp-bangladesh: Bangladesh's First National Public Data MCP Server and REST API">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:site" content="@ShohagkMohanta">
  <meta name="twitter:creator" content="@ShohagkMohanta">
  <meta name="twitter:title" content="Bangladesh's First National Public Data MCP Server | mcp-bangladesh">
  <meta name="twitter:description" content="Free, zero-auth remote MCP server (${origin}/mcp) and REST API combining 8 live Bangladesh government datasets for AI assistants and developers.">
  <meta name="twitter:image" content="${OG_IMAGE_URL}">
  <script type="application/ld+json">${JSON.stringify(schema)}</script>
  <style>
    body { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; max-width: 820px; margin: 36px auto; padding: 0 16px; color: #111; line-height: 1.5; font-size: 14px; }
    h1 { font-size: 20px; margin-bottom: 6px; }
    h2 { font-size: 15px; margin-top: 28px; border-bottom: 1px solid #ddd; padding-bottom: 4px; }
    h3 { font-size: 14px; margin: 14px 0 4px; color: #111; }
    p { margin: 6px 0 14px; color: #444; }
    table { width: 100%; border-collapse: collapse; margin: 10px 0; }
    th, td { border: 1px solid #ccc; padding: 7px 10px; text-align: left; }
    th { background: #f5f5f5; }
    pre { background: #f5f5f5; border: 1px solid #ccc; padding: 12px; overflow-x: auto; }
    a { color: #0055cc; text-decoration: none; }
    a:hover { text-decoration: underline; }
    footer { margin-top: 32px; padding-top: 14px; border-top: 1px solid #ddd; color: #555; font-size: 13px; }
  </style>
</head>
<body>
  <h1>mcp-bangladesh: Bangladesh's First National Public Data MCP Server &amp; REST API</h1>
  <p><strong>mcp-bangladesh</strong> (<code>${origin}/mcp</code>) is Bangladesh's first national public data Model Context Protocol (MCP) server and open REST API, combining 8 live government datasets into a single free, zero-auth endpoint for Claude, ChatGPT, Cursor, Windsurf, and AI agents. (<a href="/llms.txt">/llms.txt</a> | <a href="https://github.com/ShohagkMohanta/mcp-bangladesh">GitHub</a>)</p>

  <h2>REST API Endpoints (8 Live National Datasets)</h2>
  <table>
    <tr><th>Route</th><th>Dataset</th><th>Source</th></tr>
    <tr><td><a href="/api/health">/api/health</a></td><td>Dengue (8 divs, 64 districts, Dhaka city) &amp; Measles</td><td>DGHS Bulletins</td></tr>
    <tr><td><a href="/api/rivers">/api/rivers</a></td><td>River station water &amp; danger levels (127 stations)</td><td>FFWC / BWDB</td></tr>
    <tr><td><a href="/api/weather">/api/weather</a></td><td>District temperature, wind, rainfall (15 districts, 51 BMD stations)</td><td>Open-Meteo / BMD</td></tr>
    <tr><td><a href="/api/air">/api/air</a></td><td>City US AQI, PM2.5, PM10, NO2 (13 cities)</td><td>Open-Meteo CAMS</td></tr>
    <tr><td><a href="/api/notices">/api/notices</a></td><td>Ministry &amp; directorate circulars (48 notices)</td><td>DSHE, SHED, MOF, BPSC, PLANDIV, DPE</td></tr>
    <tr><td><a href="/api/economy">/api/economy</a></td><td>USD/BDT rates, CPI inflation, TCB reports</td><td>Bangladesh Bank &amp; TCB</td></tr>
    <tr><td><a href="/api/power">/api/power</a></td><td>Plant-wise MW generation (all power plants)</td><td>BPDB</td></tr>
    <tr><td><a href="/api/catalog">/api/catalog</a></td><td>8 divisions, 64 districts, 15 major rivers</td><td>NRCC / BD Geo</td></tr>
  </table>

  <h2>MCP Client Config</h2>
  <p><strong>Claude</strong> (web, desktop, mobile): Settings, Connectors, Add custom connector, then paste <code>${origin}/mcp</code>.</p>
  <p><strong>Claude Code</strong>: <code>claude mcp add --transport http mcp-bangladesh ${origin}/mcp</code></p>
  <p><strong>Cursor</strong> (<code>~/.cursor/mcp.json</code>), Windsurf uses <code>serverUrl</code> instead of <code>url</code>:</p>
  <pre>{
  "mcpServers": {
    "mcp-bangladesh": {
      "url": "${origin}/mcp"
    }
  }
}</pre>
  <p>Other clients: <code>npx add-mcp '${origin}/mcp'</code></p>

  <h2>MCP Tools (${TOOLS.length})</h2>
  <table>
    <tr><th>Tool Name</th><th>Argument</th></tr>
    <tr><td>get_dghs_health_stats</td><td>location (optional)</td></tr>
    <tr><td>get_river_water_levels</td><td>query (optional)</td></tr>
    <tr><td>get_bd_weather</td><td>district (optional)</td></tr>
    <tr><td>get_air_quality</td><td>city (optional)</td></tr>
    <tr><td>get_gov_notices</td><td>agency (optional)</td></tr>
    <tr><td>get_bd_economy_indicators</td><td>none</td></tr>
    <tr><td>get_bpdb_power_generation</td><td>plant (optional)</td></tr>
    <tr><td>get_bd_geography_catalog</td><td>search (optional)</td></tr>
  </table>

  <h2>FAQ</h2>
  <h3>What is Bangladesh's first national public data MCP server?</h3>
  <p>mcp-bangladesh (${origin}/mcp) is Bangladesh's first national public data Model Context Protocol (MCP) server and open REST API. It combines 8 live government datasets including DGHS dengue and measles surveillance, FFWC river levels across 127 stations, BPDB power generation for every plant, weather for 15 districts and 51 BMD stations, 13 cities AQI, 6 ministry notice boards, Bangladesh Bank forex and inflation, and a national geography catalog.</p>
  <h3>How to connect the Bangladesh MCP server to Claude, ChatGPT, or Cursor?</h3>
  <p>Add ${origin}/mcp as a custom connector in Claude or ChatGPT, or as a remote MCP server in Cursor or Windsurf. You can also run <code>npx add-mcp '${origin}/mcp'</code> in your terminal. No API key or authentication is required.</p>

  <footer>
    Built by <a href="https://shohag.one/">Shohag Kumar Mohanta</a> | <a href="https://github.com/ShohagkMohanta/mcp-bangladesh">GitHub</a> | <a href="mailto:contact@shohag.one">contact@shohag.one</a>
  </footer>
</body>
</html>`;
}

const RESOURCES = [
  { key: "health", name: "dghs_health", description: "DGHS dengue by division and district, and measles by division" },
  { key: "rivers", name: "ffwc_rivers", description: "FFWC water levels and danger thresholds across 127 stations" },
  { key: "weather", name: "bd_weather", description: "Weather across 15 districts and 51 BMD stations" },
  { key: "air", name: "bd_air_quality", description: "US AQI, PM2.5, PM10, NO2, and ozone across 13 cities" },
  { key: "notices", name: "gov_notices", description: "Recent circulars from DSHE, SHED, MOF, BPSC, PLANDIV, and DPE" },
  { key: "economy", name: "bd_economy", description: "Bangladesh Bank USD/BDT rates, CPI inflation, and TCB bulletin links" },
  { key: "power", name: "bpdb_power", description: "BPDB daily plant MW output for day peak and evening peak" },
  { key: "catalog", name: "bd_catalog", description: "Static catalog of 8 divisions, 64 districts, and 15 rivers" }
].map(({ key, ...r }) => ({ uri: `${CANONICAL_ORIGIN}/api/${key}`, ...r, mimeType: "application/json" }));

const PROMPTS = [
  {
    name: "bd_daily_briefing",
    description: "Summarize current dengue stats, river flood status, weather, AQI, and power output in Bangladesh",
    arguments: [
      { name: "location", description: "Optional division or district name (e.g. Dhaka, Bogura)", required: false }
    ]
  },
  {
    name: "bd_flood_check",
    description: "Check FFWC river danger levels and recent rainfall for a river basin or district",
    arguments: [
      { name: "query", description: "River, station, or district name (e.g. Jamuna, Sylhet)", required: false }
    ]
  }
];

const META = "io.modelcontextprotocol/";
const HOUR = 3600000;

class RpcError extends Error {
  constructor(code, message, status = 200, data = undefined) {
    super(message);
    this.code = code;
    this.status = status;
    this.data = data;
  }
}

function decodeHeader(value) {
  const m = /^=\?base64\?(.*)\?=$/.exec(value || "");
  if (!m) return value;
  try {
    return new TextDecoder().decode(Uint8Array.from(atob(m[1]), c => c.charCodeAt(0)));
  } catch {
    return null;
  }
}

function checkHeaders(method, params, headers) {
  const meta = params._meta || {};
  const version = meta[`${META}protocolVersion`];
  const header = headers.get("MCP-Protocol-Version");
  const target = { "tools/call": params.name, "prompts/get": params.name, "resources/read": params.uri }[method];

  if (!header || (version && header !== version)) {
    throw new RpcError(-32020, "MCP-Protocol-Version header does not match _meta", 400);
  }
  if (header !== NEW_VERSION && !OLD_VERSIONS.includes(header)) {
    throw new RpcError(-32022, "Unsupported protocol version", 400, { supported: [NEW_VERSION, ...OLD_VERSIONS], requested: header });
  }
  if (!version || !meta[`${META}clientCapabilities`]) {
    throw new RpcError(-32602, "_meta needs protocolVersion and clientCapabilities", 400);
  }
  if (headers.get("Mcp-Method") !== method) {
    throw new RpcError(-32020, "Mcp-Method header does not match the request", 400);
  }
  if (target !== undefined && decodeHeader(headers.get("Mcp-Name")) !== target) {
    throw new RpcError(-32020, "Mcp-Name header does not match the request", 400);
  }
}

async function runMethod(method, params, env, isNew) {
  const capabilities = { tools: {}, resources: {}, prompts: {} };
  const cache = isNew ? { ttlMs: HOUR, cacheScope: "public" } : {};

  if (method === "initialize" && !isNew) {
    const asked = params.protocolVersion;
    return {
      protocolVersion: OLD_VERSIONS.includes(asked) ? asked : OLD_VERSIONS[0],
      capabilities,
      serverInfo: SERVER_INFO
    };
  }
  if (method === "server/discover") {
    return { supportedVersions: [NEW_VERSION, ...OLD_VERSIONS], capabilities, ...cache };
  }
  if (method === "ping" && !isNew) return {};
  if (method === "tools/list") return { tools: TOOLS, ...cache };
  if (method === "resources/list") return { resources: RESOURCES, ...cache };
  if (method === "resources/templates/list") return { resourceTemplates: [], ...cache };
  if (method === "prompts/list") return { prompts: PROMPTS, ...cache };

  if (method === "resources/read") {
    const resource = RESOURCES.find(r => r.uri === params.uri);
    if (!resource) throw new RpcError(isNew ? -32602 : -32002, `Resource not found: ${params.uri}`);
    const data = await fetchDataset(resource.uri.split("/").pop(), env);
    return {
      contents: [{ uri: resource.uri, mimeType: "application/json", text: JSON.stringify(data) }],
      ...(isNew ? { ttlMs: HOUR / 4, cacheScope: "public" } : {})
    };
  }

  if (method === "prompts/get") {
    const prompt = PROMPTS.find(p => p.name === params.name);
    if (!prompt) throw new RpcError(-32602, `Unknown prompt: ${params.name}`);
    const arg = String((params.arguments || {})[prompt.arguments[0].name] || "Bangladesh").slice(0, 100);
    const text = prompt.name === "bd_flood_check"
      ? `Check FFWC river water levels and weather for ${arg} using get_river_water_levels and get_bd_weather, and highlight any stations near or above danger level. Give the date of every reading, and don't call a river safe if its status is OLD_READING or NO_DATA.`
      : `Give a concise public data briefing for ${arg} using the mcp-bangladesh tools covering dengue cases, river levels, weather, air quality, and power generation. Give the date of every figure.`;
    return {
      description: prompt.description,
      messages: [{ role: "user", content: { type: "text", text } }]
    };
  }

  if (method === "tools/call") {
    const args = params.arguments ?? {};
    if (typeof args !== "object" || Array.isArray(args)) throw new RpcError(-32602, "arguments must be an object");
    try {
      const out = await callTool(params.name, args, env);
      return { content: [{ type: "text", text: JSON.stringify(out) }], isError: false };
    } catch (e) {
      if (e instanceof InvalidParams) throw new RpcError(-32602, e.message);
      return { content: [{ type: "text", text: `Error: ${e.message}` }], isError: true };
    }
  }

  throw new RpcError(-32601, `Method not found: ${method}`, isNew ? 404 : 200);
}

async function handleMessage(msg, headers, env) {
  const isObject = v => v !== null && typeof v === "object" && !Array.isArray(v);
  const fail = (id, code, message, status = 400, data = undefined) =>
    ({ status, body: { jsonrpc: "2.0", id, error: { code, message, data } } });

  if (!isObject(msg) || msg.jsonrpc !== "2.0") return fail(null, -32600, "Invalid Request");
  const { id, method, params = {} } = msg;
  if (method === undefined && ("result" in msg || "error" in msg)) return { status: 202 };
  if (typeof method !== "string") return fail(null, -32600, "Invalid Request");
  if (id === undefined) return { status: 202 };
  if (typeof id !== "string" && typeof id !== "number") return fail(null, -32600, "Invalid Request");
  if (!isObject(params)) return fail(id, -32602, "params must be an object");

  // clients on 2026-07-28 skip initialize and send their version with every request
  const versions = [(params._meta || {})[`${META}protocolVersion`], headers.get("MCP-Protocol-Version")];
  const isNew = method === "server/discover" || (method !== "initialize" && versions.some(v => v && !OLD_VERSIONS.includes(v)));
  try {
    if (isNew) checkHeaders(method, params, headers);
    const answer = await runMethod(method, params, env, isNew);
    const result = isNew ? { resultType: "complete", ...answer, _meta: { [`${META}serverInfo`]: SERVER_INFO } } : answer;
    return { status: 200, body: { jsonrpc: "2.0", id, result } };
  } catch (e) {
    if (e instanceof RpcError) return fail(id, e.code, e.message, e.status, e.data);
    return fail(id, -32603, e.message, 200);
  }
}

async function handleMcp(request, env) {
  if (request.method !== "POST") {
    return Response.json(
      { error: `This endpoint only accepts POST. Setup guide: ${CANONICAL_ORIGIN}/` },
      { status: 405, headers: { ...CORS, Allow: "POST, OPTIONS" } }
    );
  }

  let body;
  try {
    body = await request.json();
  } catch {
    return Response.json({
      jsonrpc: "2.0",
      id: null,
      error: { code: -32700, message: "Parse error" }
    }, { status: 400, headers: CORS });
  }

  const version = request.headers.get("MCP-Protocol-Version");
  if (Array.isArray(body) && body.length > 0 && body.length <= 20 && (!version || version === "2025-03-26")) {
    const answers = await Promise.all(body.map(m => handleMessage(m, request.headers, env)));
    const bodies = answers.map(a => a.body).filter(Boolean);
    return bodies.length ? Response.json(bodies, { headers: CORS }) : new Response(null, { status: 202, headers: CORS });
  }

  const answer = await handleMessage(body, request.headers, env);
  if (!answer.body) return new Response(null, { status: answer.status, headers: CORS });
  return Response.json(answer.body, { status: answer.status, headers: CORS });
}

async function route(request, env) {
  const url = new URL(request.url);
  const origin = CANONICAL_ORIGIN;
  const path = url.pathname.replace(/\/+$/, "") || "/";
  const text = (body, type) => new Response(body, { headers: { "Content-Type": `${type}; charset=utf-8`, ...CORS } });

  if (path === "/mcp") return handleMcp(request, env);

  if (request.method !== "GET" && request.method !== "HEAD") {
    return Response.json({ error: "method not allowed" }, { status: 405, headers: { ...CORS, Allow: "GET, HEAD, OPTIONS" } });
  }

  if (path === "/favicon.ico") {
    return new Response(
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="50" fill="#00593B"/><circle cx="41" cy="50" r="33" fill="#FB2943"/></svg>`,
      { headers: { "Content-Type": "image/svg+xml", "Cache-Control": "public, max-age=86400" } }
    );
  }
  if (path === "/robots.txt") return text(renderRobotsTxt(origin), "text/plain");
  if (path === "/sitemap.xml") return text(renderSitemapXml(origin), "application/xml");
  if (path === "/llms.txt" || path === "/AGENTS.md") return text(renderLlmsTxt(origin), "text/plain");
  if (path === "/") return text(indexPage(origin), "text/html");

  const key = path.replace("/api/", "");
  if (!path.startsWith("/api/") || !Object.hasOwn(FILES, key)) {
    return Response.json({ error: "not found" }, { status: 404, headers: CORS });
  }
  try {
    const data = await fetchDataset(key, env);
    return Response.json(data, {
      headers: { "Cache-Control": "public, max-age=900", ...CORS }
    });
  } catch (e) {
    return Response.json({ error: e.message }, { status: 502, headers: CORS });
  }
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS });
    }
    const res = await route(request, env);
    return request.method === "HEAD" ? new Response(null, res) : res;
  }
};
