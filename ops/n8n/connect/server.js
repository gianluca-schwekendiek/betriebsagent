// Applies connections from the app to n8n with the n8n CLI, as ops/n8n/import.sh does at start
// (decision 0053). Only reachable inside the compose network and only with X-Connect-Token.
// It never logs request bodies: they carry the credentials of the connected system.
"use strict";

const crypto = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const { execFile } = require("node:child_process");

const PORT = 5679;
const MAX_BODY_BYTES = 2_000_000;
const CLI_TIMEOUT_MS = 180_000;
// Only connections made through the app: the IDs of the repo's workflows and credentials
// (PipelineToken001, MockToken0000001, JiraRead00000001, …) can never be overwritten from here.
const OWN_ID = /^Conn[A-Za-z0-9]{12}$/;
// Workflows may also use the fixed webhook credential that n8n-import keeps up to date.
const SHARED_CREDENTIALS = new Set(["PipelineToken001"]);
const CREDENTIAL_TYPES = new Set(["jiraSoftwareCloudApi", "httpHeaderAuth"]);

const token = fs.readFileSync("/run/secrets/n8n_connect_token", "utf8").trim();
let queue = Promise.resolve();

function log(message) {
  process.stdout.write(`${new Date().toISOString()} ${message}\n`);
}

function authorized(request) {
  const given = Buffer.from(String(request.headers["x-connect-token"] || ""));
  const wanted = Buffer.from(token);
  return given.length === wanted.length && crypto.timingSafeEqual(given, wanted);
}

function n8n(args) {
  return new Promise((resolve, reject) => {
    // The CLI output can echo what it imported: it is never passed on or logged.
    execFile("n8n", args, { timeout: CLI_TIMEOUT_MS }, (error) => {
      if (error) reject(new Error(`n8n ${args[0]} failed`));
      else resolve();
    });
  });
}

class InvalidRequest extends Error {}

function checkCredential(credential) {
  if (!credential || typeof credential !== "object") throw new InvalidRequest("credential");
  const { id, name, type, data } = credential;
  if (!OWN_ID.test(id || "") || typeof name !== "string" || !name || name.length > 64) {
    throw new InvalidRequest("credential id or name");
  }
  if (!CREDENTIAL_TYPES.has(type) || !data || typeof data !== "object") {
    throw new InvalidRequest("credential type or data");
  }
  return { id, name, type, data };
}

function checkWorkflow(workflow) {
  if (!workflow || typeof workflow !== "object" || !OWN_ID.test(workflow.id || "")) {
    throw new InvalidRequest("workflow id");
  }
  if (!Array.isArray(workflow.nodes) || typeof workflow.connections !== "object") {
    throw new InvalidRequest("workflow nodes");
  }
  for (const node of workflow.nodes) {
    for (const reference of Object.values(node.credentials || {})) {
      const id = reference && reference.id;
      if (!OWN_ID.test(id || "") && !SHARED_CREDENTIALS.has(id)) {
        throw new InvalidRequest("credential reference");
      }
    }
  }
  return { ...workflow, active: false };
}

function checkIds(ids) {
  if (!Array.isArray(ids) || ids.length === 0 || ids.length > 10 || !ids.every((id) => OWN_ID.test(id))) {
    throw new InvalidRequest("ids");
  }
  return ids;
}

async function importAll(body) {
  const credentials = (body.credentials || []).map(checkCredential);
  const workflows = (body.workflows || []).map(checkWorkflow);
  if (credentials.length + workflows.length === 0) throw new InvalidRequest("nothing to import");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "connect-"));
  try {
    if (credentials.length > 0) {
      const file = path.join(dir, "credentials.json");
      fs.writeFileSync(file, JSON.stringify(credentials), { mode: 0o600 });
      await n8n(["import:credentials", `--input=${file}`]);
    }
    if (workflows.length > 0) {
      const folder = path.join(dir, "workflows");
      fs.mkdirSync(folder, { mode: 0o700 });
      for (const workflow of workflows) {
        fs.writeFileSync(path.join(folder, `${workflow.id}.json`), JSON.stringify(workflow), { mode: 0o600 });
      }
      await n8n(["import:workflow", "--separate", `--input=${folder}`]);
    }
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  log(`imported credentials=${credentials.map((c) => c.id).join(",") || "-"} workflows=${workflows.map((w) => w.id).join(",") || "-"}`);
}

async function setPublished(ids, published) {
  for (const id of checkIds(ids)) {
    await n8n([published ? "publish:workflow" : "unpublish:workflow", `--id=${id}`]);
  }
  log(`${published ? "published" : "unpublished"} ${ids.join(",")}`);
}

const ROUTES = {
  "/import": (body) => importAll(body),
  "/publish": (body) => setPublished(body.ids, true),
  "/unpublish": (body) => setPublished(body.ids, false),
};

function reply(response, status, payload) {
  response.writeHead(status, { "content-type": "application/json" });
  response.end(JSON.stringify(payload));
}

function readBody(request) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    request.on("data", (chunk) => {
      size += chunk.length;
      if (size > MAX_BODY_BYTES) {
        reject(new InvalidRequest("too large"));
        request.destroy();
      } else {
        chunks.push(chunk);
      }
    });
    request.on("end", () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}"));
      } catch {
        reject(new InvalidRequest("json"));
      }
    });
    request.on("error", reject);
  });
}

const server = http.createServer(async (request, response) => {
  if (request.method === "GET" && request.url === "/health") return reply(response, 200, { ok: true });
  const route = request.method === "POST" ? ROUTES[request.url] : undefined;
  if (!route) return reply(response, 404, { error: "not_found" });
  if (!authorized(request)) return reply(response, 401, { error: "unauthorized" });
  let body;
  try {
    body = await readBody(request);
  } catch {
    return reply(response, 400, { error: "invalid_request" });
  }
  // One operation at a time: the CLI imports and publishes in the same database.
  const run = queue.then(() => route(body));
  queue = run.catch(() => undefined);
  try {
    await run;
    reply(response, 200, { ok: true });
  } catch (error) {
    if (error instanceof InvalidRequest) {
      log(`refused ${request.url}: ${error.message}`);
      reply(response, 400, { error: "invalid_request" });
    } else {
      log(`failed ${request.url}: ${error.message}`);
      reply(response, 502, { error: "n8n_cli_failed" });
    }
  }
});

server.listen(PORT, "0.0.0.0", () => log(`n8n-connect listening on ${PORT}`));
