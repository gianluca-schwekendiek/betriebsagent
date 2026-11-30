// Usage: node jira-published.js <pipelines dir> <export dir>
// Prints the IDs of Jira workflows that are still published in n8n although JIRA_SITE_URL is not
// set (one per line). Only workflows from the repo that use the Jira site count.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { SITE_PLACEHOLDER, jiraSite } = require("./jira-site.js");

const [pipelinesDir, exportDir] = process.argv.slice(2);

if (!jiraSite()) {
  const published = new Set();
  for (const file of fs.readdirSync(exportDir)) {
    const workflow = JSON.parse(fs.readFileSync(path.join(exportDir, file), "utf8"));
    if (workflow.active || workflow.activeVersionId) published.add(workflow.id);
  }
  for (const program of fs.readdirSync(pipelinesDir).sort()) {
    const dir = path.join(pipelinesDir, program, "workflows");
    if (!fs.existsSync(dir)) continue;
    for (const name of fs.readdirSync(dir).sort()) {
      if (!name.endsWith(".json")) continue;
      const source = fs.readFileSync(path.join(dir, name), "utf8");
      if (!source.includes(SITE_PLACEHOLDER)) continue;
      const { id } = JSON.parse(source);
      if (published.has(id)) process.stdout.write(`${id}\n`);
    }
  }
}
