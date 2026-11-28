// Usage: node changed-workflows.js <pipelines dir> <export dir> <target dir>
// Copies every repo workflow that is missing in n8n, differs from it or is not published in its
// current version to the target directory and prints its ID (one per line).
// Jira workflows get the site from JIRA_SITE_URL and are skipped if it is not set.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { SITE_PLACEHOLDER, jiraSite } = require("./jira-site.js");

const FIELDS = ["name", "nodes", "connections", "settings"];
const [pipelinesDir, exportDir, targetDir] = process.argv.slice(2);
const site = jiraSite();

const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8"));

// Key order does not matter, array order does.
function sortKeys(value) {
  if (Array.isArray(value)) return value.map(sortKeys);
  if (value === null || typeof value !== "object") return value;
  return Object.fromEntries(
    Object.keys(value)
      .sort()
      .map((key) => [key, sortKeys(value[key])]),
  );
}

const fingerprint = (workflow) =>
  JSON.stringify(FIELDS.map((field) => sortKeys(workflow[field] ?? null)));

function isCurrent(wanted, current) {
  return (
    current !== undefined &&
    current.active === true &&
    !current.isArchived &&
    Boolean(current.versionId) &&
    current.versionId === current.activeVersionId &&
    fingerprint(wanted) === fingerprint(current)
  );
}

const inN8n = new Map();
for (const file of fs.readdirSync(exportDir)) {
  const workflow = readJson(path.join(exportDir, file));
  inN8n.set(workflow.id, workflow);
}

for (const program of fs.readdirSync(pipelinesDir).sort()) {
  const dir = path.join(pipelinesDir, program, "workflows");
  if (!fs.existsSync(dir)) continue;
  for (const name of fs.readdirSync(dir).sort()) {
    if (!name.endsWith(".json")) continue;
    const source = fs.readFileSync(path.join(dir, name), "utf8");
    if (!site && source.includes(SITE_PLACEHOLDER)) continue;
    const workflow = JSON.parse(source.replaceAll(SITE_PLACEHOLDER, site));
    if (isCurrent(workflow, inN8n.get(workflow.id))) continue;
    fs.writeFileSync(path.join(targetDir, `${workflow.id}.json`), JSON.stringify(workflow));
    process.stdout.write(`${workflow.id}\n`);
  }
}
