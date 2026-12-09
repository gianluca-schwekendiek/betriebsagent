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
// gmailOAuth2 only without secret values (disconnecting); with a token only through /oauth/google.
// httpBasicAuth: address and password of a mailbox for mail-bridge (decision 0061).
const CREDENTIAL_TYPES = new Set(["jiraSoftwareCloudApi", "httpHeaderAuth", "gmailOAuth2", "httpBasicAuth"]);
const SECRET_FIELDS = ["clientId", "clientSecret", "oauthTokenData"];

// Gmail (decision 0060): the OAuth client of google-key, read only here. The app sends the code of
// the sign-in; the token goes straight into n8n and is never sent back or logged.
const GOOGLE_SECRETS = "/run/google-secrets";
// Google's sign-in, and the mock's for the tests with a fixed test client instead of google-key's.
// Each also fixes the only host the credential may be sent to.
const GOOGLE = {
  auth: "https://accounts.google.com/o/oauth2/v2/auth",
  token: "https://oauth2.googleapis.com/token",
  domain: "gmail.googleapis.com",
};
const GOOGLE_MOCK = {
  auth: "http://mocks:8100/gmail/authorize",
  token: "http://mocks:8100/gmail/token",
  domain: "mocks",
  client: { clientId: "mock-client", clientSecret: "mock-client-secret" },
};
const TOKEN_TIMEOUT_MS = 20_000;
// The scopes of n8n's credential type gmailOAuth2 (its hidden field `scope`), so the token fits it.
const GMAIL_SCOPES = [
  "https://www.googleapis.com/auth/gmail.labels",
  "https://www.googleapis.com/auth/gmail.addons.current.action.compose",
  "https://www.googleapis.com/auth/gmail.addons.current.message.action",
  "https://mail.google.com/",
  "https://www.googleapis.com/auth/gmail.modify",
  "https://www.googleapis.com/auth/gmail.compose",
];
const CALLBACK = /^https:\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?\/api\/pipelines\/oauth\/google\/callback$/;
const STATE = /^[A-Za-z0-9._-]{16,512}$/;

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
// Answered with this code: safe to store and show in the app.
class Refused extends Error {}

function checkCredential(credential) {
  if (!credential || typeof credential !== "object") throw new InvalidRequest("credential");
  const { id, name, type, data } = credential;
  if (!OWN_ID.test(id || "") || typeof name !== "string" || !name || name.length > 64) {
    throw new InvalidRequest("credential id or name");
  }
  if (!CREDENTIAL_TYPES.has(type) || !data || typeof data !== "object") {
    throw new InvalidRequest("credential type or data");
  }
  if (type === "gmailOAuth2" && SECRET_FIELDS.some((field) => field in data)) {
    throw new InvalidRequest("gmail credential with secrets");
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

async function importCredentials(credentials) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "connect-"));
  try {
    const file = path.join(dir, "credentials.json");
    fs.writeFileSync(file, JSON.stringify(credentials), { mode: 0o600 });
    await n8n(["import:credentials", `--input=${file}`]);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

function googleClient() {
  try {
    const read = (name) => fs.readFileSync(path.join(GOOGLE_SECRETS, name), "utf8").trim();
    const client = { clientId: read("google_client_id"), clientSecret: read("google_client_secret") };
    if (client.clientId && client.clientSecret) return client;
  } catch {
    // missing: google-key has not been run
  }
  throw new Refused("google_not_set_up");
}

function provider(body) {
  if (body.mock === true) return { ...GOOGLE_MOCK };
  if (body.mock !== false) throw new InvalidRequest("mock");
  return { ...GOOGLE, client: googleClient() };
}

function checkRedirect(uri) {
  if (typeof uri !== "string" || !CALLBACK.test(uri)) throw new InvalidRequest("redirect_uri");
  return uri;
}

async function googleLink(body) {
  const google = provider(body);
  if (typeof body.state !== "string" || !STATE.test(body.state)) throw new InvalidRequest("state");
  const url = new URL(google.auth);
  url.search = new URLSearchParams({
    client_id: google.client.clientId,
    redirect_uri: checkRedirect(body.redirect_uri),
    response_type: "code",
    scope: GMAIL_SCOPES.join(" "),
    // A refresh token, also on a second sign-in: n8n renews the access token with it.
    access_type: "offline",
    prompt: "consent",
    state: body.state,
  }).toString();
  return { url: url.toString() };
}

async function googleConnect(body) {
  const google = provider(body);
  const { clientId, clientSecret } = google.client;
  if (typeof body.code !== "string" || !body.code || body.code.length > 2048) {
    throw new InvalidRequest("code");
  }
  const redirectUri = checkRedirect(body.redirect_uri);
  const { id, name } = body.credential || {};
  if (!OWN_ID.test(id || "") || typeof name !== "string" || !name || name.length > 64) {
    throw new InvalidRequest("credential id or name");
  }
  let reply;
  try {
    reply = await fetch(google.token, {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        code: body.code,
        client_id: clientId,
        client_secret: clientSecret,
        redirect_uri: redirectUri,
        grant_type: "authorization_code",
      }),
      signal: AbortSignal.timeout(TOKEN_TIMEOUT_MS),
    });
  } catch {
    throw new Refused("google_unreachable");
  }
  if (!reply.ok) throw new Refused("google_refused");
  const token = await reply.json().catch(() => ({}));
  if (typeof token.access_token !== "string" || typeof token.refresh_token !== "string") {
    throw new Refused("no_refresh_token");
  }
  const seconds = Number(token.expires_in) > 0 ? Number(token.expires_in) : 3600;
  // The fields n8n stores after its own sign-in: the answer of Google and when it expires.
  const oauthTokenData = { ...token, n8n_expires_at: String(Date.now() + seconds * 1000) };
  await importCredentials([
    {
      id,
      name,
      type: "gmailOAuth2",
      data: {
        clientId,
        clientSecret,
        oauthTokenData,
        allowedHttpRequestDomains: "domains",
        allowedDomains: google.domain,
      },
    },
  ]);
  log(`imported credentials=${id} (gmail sign-in)`);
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
  "/oauth/google/link": (body) => googleLink(body),
  "/oauth/google/connect": (body) => googleConnect(body),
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
    reply(response, 200, { ok: true, ...((await run) || {}) });
  } catch (error) {
    if (error instanceof Refused) {
      log(`refused ${request.url}: ${error.message}`);
      reply(response, 409, { error: error.message });
    } else if (error instanceof InvalidRequest) {
      log(`refused ${request.url}: ${error.message}`);
      reply(response, 400, { error: "invalid_request" });
    } else {
      log(`failed ${request.url}: ${error.message}`);
      reply(response, 502, { error: "n8n_cli_failed" });
    }
  }
});

server.listen(PORT, "0.0.0.0", () => log(`n8n-connect listening on ${PORT}`));
