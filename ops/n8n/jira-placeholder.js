// Usage: node jira-placeholder.js <credential export> <target file>
// Writes an empty Jira credential to the target file, but only if n8n has none yet: importing an
// existing credential would overwrite the API token entered in the editor.
"use strict";

const fs = require("node:fs");
const { jiraSite } = require("./jira-site.js");

const JIRA_ID = "JiraCredential01";
const ALWAYS_PRESENT_ID = "PipelineToken001";

const [exportFile, targetFile] = process.argv.slice(2);
const ids = new Set(JSON.parse(fs.readFileSync(exportFile, "utf8")).map(({ id }) => id));
if (!ids.has(ALWAYS_PRESENT_ID)) {
  throw new Error("credential export is incomplete, not touching the Jira credential");
}

const site = jiraSite();
if (site && !ids.has(JIRA_ID)) {
  const data = {
    email: "",
    apiToken: "",
    domain: site,
    allowedHttpRequestDomains: "domains",
    allowedDomains: new URL(site).hostname,
  };
  const credential = { id: JIRA_ID, name: "jira", type: "jiraSoftwareCloudApi", data };
  fs.writeFileSync(targetFile, JSON.stringify([credential]));
}
