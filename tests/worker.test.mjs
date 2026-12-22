import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const code = fs.readFileSync(new URL("../worker/index.js", import.meta.url));
const { default: worker } = await import(`data:text/javascript;base64,${code.toString("base64")}`);

let edit = data => data;
globalThis.fetch = async url => {
  const file = new URL(`samples/data/${String(url).split("/").pop()}`, import.meta.url);
  return Response.json(edit(JSON.parse(fs.readFileSync(file, "utf8"))));
};

const call = (method, path, body, headers = {}) =>
  worker.fetch(new Request(`https://mcp.shohag.one${path}`, { method, headers, body }), {});

async function rpc(method, params = {}, headers = {}) {
  const res = await call("POST", "/mcp", JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }), headers);
  return { status: res.status, ...(await res.json()) };
}

async function tool(name, args = {}) {
  const { result } = await rpc("tools/call", { name, arguments: args });
  return result.isError ? result.content[0].text : JSON.parse(result.content[0].text);
}

const VERSION = "2026-07-28";
const META = { "io.modelcontextprotocol/protocolVersion": VERSION, "io.modelcontextprotocol/clientCapabilities": {} };
const newRpc = (method, params = {}, headers = {}) => rpc(method, { ...params, _meta: META }, {
  "MCP-Protocol-Version": VERSION,
  "Mcp-Method": method,
  ...(params.name || params.uri ? { "Mcp-Name": params.name || params.uri } : {}),
  ...headers
});

test("district search", async () => {
  const cases = {
    "Chapainawabganj": "Chapainawabganj", "Chapai Nawabganj": "Chapainawabganj", "nawabganj": "Chapainawabganj",
    "Bogra": "Bogura", "Bogura district": "Bogura", "Comilla": "Cumilla", "coxs bazar": "Cox's Bazar", "Cox’s Bazar": "Cox's Bazar"
  };
  for (const [location, name] of Object.entries(cases)) {
    const { dengue } = await tool("get_dghs_health_stats", { location });
    assert.deepEqual(dengue.districts.map(d => d.district), [name], location);
  }
  assert.ok((await tool("get_dghs_health_stats", { location: "Dhaka" })).dengue.dhaka_city);
  assert.match((await tool("get_dghs_health_stats", { location: "Atlantis" })).message, /no match/);
});

test("plant search", async () => {
  const names = async plant => (await tool("get_bpdb_power_generation", { plant })).plants.map(p => p.plant_name).join();
  assert.match(await names("Rampal"), /Maitree/);
  assert.match(await names("Kaptai"), /Karnaphuli Hydro/);
  assert.match(await names("Bogra"), /bogra/i);
  assert.match(await names("import"), /Adani/);
  assert.equal((await names("Ashuganj Power Plant")).split(",").length, 9);
  assert.equal((await tool("get_bpdb_power_generation", { plant: "Payra" })).national, undefined);
});

test("river search", async () => {
  const { stations } = await tool("get_river_water_levels", { query: "Jamuna River" });
  assert.ok(stations.length >= 10 && stations.every(s => s.river.includes("Jamuna")));
  const all = await tool("get_river_water_levels");
  assert.equal(all.total_stations, 127);
  assert.ok(all.stations.every(s => s.status !== "OLD_READING"));

  edit = data => ({ ...data, stations: data.stations.map(s => ({ ...s, status: "OLD_READING" })) });
  const old = await tool("get_river_water_levels");
  edit = data => data;
  assert.ok(old.count > 0 && old.stations.every(s => s.recorded_at === old.latest_reading));
});

test("weather has bmd stations", async () => {
  const { districts, bmd_stations } = await tool("get_bd_weather", { district: "Naogaon" });
  assert.deepEqual([districts[0].district, bmd_stations[0].station], ["Naogaon", "Badalgachhi"]);
});

test("answers stay small", async () => {
  for (const name of ["get_dghs_health_stats", "get_river_water_levels", "get_bd_weather", "get_gov_notices", "get_bpdb_power_generation"]) {
    const size = JSON.stringify(await tool(name)).length;
    assert.ok(size < 30000, `${name} ${size}`);
  }
});

test("stale data has a warning", async () => {
  edit = data => ({ ...data, stale: true, error: "generation: misc.bpdb.gov.bd timed out" });
  const answer = await tool("get_bpdb_power_generation");
  edit = data => data;
  assert.match(answer.warning, /timed out/);
});

test("old clients", async () => {
  assert.equal((await rpc("initialize", { protocolVersion: "2025-06-18" })).result.protocolVersion, "2025-06-18");
  assert.equal((await rpc("initialize", { protocolVersion: "1999-01-01" })).result.protocolVersion, "2025-11-25");
  assert.equal((await rpc("tools/list")).result.tools.length, 8);
  assert.equal((await rpc("prompts/list")).result.prompts.length, 2);
  assert.equal((await rpc("resources/read", { uri: "https://mcp.shohag.one/api/power" })).result.contents.length, 1);
  assert.equal((await call("POST", "/mcp", '{"jsonrpc":"2.0","method":"notifications/initialized"}')).status, 202);
});

test("2026-07-28 clients", async () => {
  const { result } = await newRpc("server/discover");
  assert.equal(result.resultType, "complete");
  assert.ok(result.supportedVersions.includes(VERSION));
  assert.equal((await newRpc("tools/list")).result.tools.length, 8);
  assert.equal((await newRpc("tools/call", { name: "get_bd_weather", arguments: {} })).result.isError, false);
  assert.equal((await newRpc("ping")).status, 404);
  assert.equal((await newRpc("tools/list", {}, { "Mcp-Method": "ping" })).error.code, -32020);
  assert.equal((await newRpc("tools/call", { name: "get_bd_weather" }, { "Mcp-Name": "x" })).error.code, -32020);
  assert.equal((await rpc("tools/list", {}, { "MCP-Protocol-Version": "1999-01-01" })).error.code, -32022);
});

test("bad requests", async () => {
  for (const body of ["null", "[]", "{}", "not json", '{"jsonrpc":"2.0","id":1,"method":5}', '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":[]}']) {
    const res = await call("POST", "/mcp", body);
    assert.equal(res.status, 400, body);
    assert.ok((await res.json()).error, body);
  }
  assert.equal((await rpc("tools/call", { name: "nope" })).error.code, -32602);
  assert.equal((await rpc("prompts/get", { name: "nope" })).error.code, -32602);
  assert.equal((await rpc("nope")).error.code, -32601);
  assert.match(await tool("get_bd_weather", { city: "Dhaka" }), /use "district"/);
  assert.match(await tool("get_bd_weather", { district: 5 }), /must be a string/);
});

test("rest routes", async () => {
  for (const path of ["/", "/llms.txt", "/api/health", "/api/catalog", "/robots.txt", "/sitemap.xml"]) {
    assert.equal((await call("GET", path)).status, 200, path);
    const head = await call("HEAD", path);
    assert.deepEqual([head.status, await head.text()], [200, ""], path);
  }
  assert.equal((await call("GET", "/mcp")).status, 405);
  assert.equal((await call("GET", "/api/constructor")).status, 404);
  assert.equal((await call("OPTIONS", "/mcp")).status, 204);
});
