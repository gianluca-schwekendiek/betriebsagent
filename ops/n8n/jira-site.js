// The Jira site comes from JIRA_SITE_URL, so it is not part of the repo. Errors never print it.
"use strict";

const SITE_PLACEHOLDER = "https://jira-site.invalid";

// Returns "" if Jira is not configured.
function jiraSite() {
  const site = process.env.JIRA_SITE_URL || "";
  if (site && !/^https:\/\/[a-z0-9][a-z0-9-]*\.atlassian\.net$/.test(site)) {
    throw new Error("JIRA_SITE_URL must look like https://<site>.atlassian.net (no trailing slash)");
  }
  return site;
}

module.exports = { SITE_PLACEHOLDER, jiraSite };
