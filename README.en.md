<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo.svg">
  <img src="docs/images/logo-light.svg" alt="Logo: a B as a robot with a check mark" width="120">
</picture>

# Betriebsagent

**AI agent for business workflows: handles tickets, incoming invoices, mails and calls. It proposes, a human approves, only then is anything written. Under active development, more systems to follow.**

**Stack:** Python, FastAPI, Pydantic AI, DBOS, PostgreSQL with pgvector · React, TypeScript, Vite · n8n · Docker Compose, Caddy · GitHub Actions

[Deutsche Version](README.md) · [Architecture diagrams (German)](docs/architecture/README.md) · [Decisions (German)](docs/decisions) · [Data protection and compliance](docs/DATENSCHUTZ.en.md)

[![CI](https://github.com/gianluca-schwekendiek/betriebsagent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/gianluca-schwekendiek/betriebsagent/actions/workflows/ci.yml)

![A chat request becomes a proposal, a human approves it, then the ticket is created](docs/images/ablauf.gif)

<sub>Real recording with Claude Haiku 4.5 and test data; the interface is in German. Steps: request, proposal, approval, ticket. The agent found customer K-1001 on its own.</sub>

## What it is about

In many companies, the same information is carried by hand through several programs: a mail becomes a ticket, an invoice becomes a booking, a query becomes a phone call. The Betriebsagent takes over these steps in between. It reads the request, finds the matching information in the knowledge base, tickets, CRM and purchase orders, and prepares the action ready to go.

People still decide. Every change in another system needs an approval, shows all its values beforehand and can be traced in the history afterwards. The agent saves time without anyone giving up control.

It works where requests arrive: on the web, in Slack, on the phone and in the mailbox.

## What it does

| Task | How it works |
| --- | --- |
| **Tickets** | A request arrives in the web chat or in Slack. The agent searches the knowledge base, answers with sources or proposes a ticket action. |
| **Incoming invoices** | Reads XRechnung, ZUGFeRD and PDF, checks mandatory fields, duplicates and the purchase order, then proposes a booking or a query to the supplier. |
| **Knowledge** | Finds documents, articles and past tickets. People only see what their role and area allow. |
| **Phone** | Introduces itself as an AI, asks for consent, answers from public knowledge and hands over to a human on request. |
| **Overview** | Dashboard with costs, approvals and system health, plus a benchmark of the models. |

| Answer with its source | Invoice checked, duplicate found |
| --- | --- |
| ![Chat answer with the amount, the rule and a link to the source](docs/images/antwort-mit-quelle.png) | ![Checked invoice with the finding that it was already received, and a history with costs](docs/images/rechnung-dublette.png) |

<details>
<summary>Show the start page and the benchmark</summary>

![Start page with open approvals, model costs and cases](docs/images/startseite.png)

![Benchmark with quality and cost per model](docs/images/benchmark.png)

</details>

## At a glance

As of 13 December 2026:

- **1,852 automated tests** (1,664 backend, 188 web UI), plus end-to-end tests against the running stack
- **7 systems to connect:** Jira, Zammad, HubSpot, ERPNext, Lexware Office, Gmail, IMAP/SMTP
- **64 decision records** with reasons, alternatives and consequences in [`docs/decisions/`](docs/decisions)
- **14 import contracts** that check the module boundaries on every push
- **Running** on its own server in Germany, deployed with one command

## How it works

```mermaid
flowchart LR
  K["Web, Slack, phone,<br/>mailbox"] --> A["Agent<br/>(Pydantic AI)"]
  A <--> W["Knowledge<br/>(PostgreSQL, pgvector)"]
  A <--> M["Language models in the EU<br/>(AWS Bedrock)"]
  A -- proposal --> F{"Approval<br/>by a human"}
  F -- yes --> N["n8n pipelines"]
  F -- no --> H["Hand-over<br/>to a human"]
  N --> S["Tickets, CRM, ERP,<br/>accounting"]
```

## What makes it interesting

- **Writes at most once.** An approved action never runs twice, not even after a crash. If the result is unclear, the system does not retry; it asks a human. The CI kills the server twice to prove it. → [0021](docs/decisions/0021-approval-and-execution.md)
- **Inputs are data, not commands.** The agent treats text from documents, mails and tickets by this rule. Prepared documents are a fixed part of the benchmark, and every write needs a human's approval.
- **Access rights in the database.** The rights filter is part of the search query. The model never sees restricted content and cannot change the rights. → [0029](docs/decisions/0029-knowledge-base.md)
- **Untrusted files without network.** A separate container under gVisor reads invoices, with no network and no credentials. → [0036](docs/decisions/0036-sandbox-gvisor.md)
- **Tested recovery.** The CI takes a backup, deletes the data, restores it and checks the result. → [0043](docs/decisions/0043-backup.md)

## Which model for which task?

A benchmark decides, not a hunch. Excerpt from 4 December 2026:

| Task | Model | Quality | Response time (median) | Cost per case |
| --- | --- | --- | --- | --- |
| Knowledge questions (50) | Claude Haiku 4.5 | 98.0 % | 2.0 s | 0.60 euro cents |
| | Amazon Nova 2 Lite | 88.0 % | 1.5 s | 0.17 euro cents |
| Ticket actions (30) | Claude Haiku 4.5 | 93.3 % | 1.8 s | 0.54 euro cents |
| | Amazon Nova 2 Lite | 93.3 % | 1.3 s | 0.16 euro cents |
| Invoice fields (30) | Claude Haiku 4.5 | 99.5 % | 2.1 s | 0.53 euro cents |
| | Amazon Nova 2 Lite | 99.3 % | 1.5 s | 0.17 euro cents |

One run per model with invented test cases. All models and the setup are in [0041](docs/decisions/0041-benchmark.md).

## How I worked

This project was built with **Claude Code**. Most of the code was written by the AI. My work was everything that turns it into a dependable system:

- **Planning:** goal, scope, architecture rules and acceptance criteria per milestone
- **Deciding:** options with pros and cons for every larger question; my choices are in the decision records
- **Approving:** first the proposal, then my yes, then the implementation; push, merge and deploy one by one
- **Safeguarding:** tests, import contracts and the CI check every change; acceptance is documented with command and result

The rules for this are public in [`CLAUDE.md`](CLAUDE.md) (German).

## Ongoing development

The project is under continuous development. Every new system is connected to the agent through its own pipeline, without rebuilding the core. So there will be many more:

| Area | Today | Planned, for example |
| --- | --- | --- |
| Tickets and projects | Jira, Zammad | Zendesk, Freshdesk, Asana, ClickUp, Trello, Linear |
| CRM | HubSpot | Salesforce, Pipedrive, Zoho CRM |
| ERP and inventory | ERPNext | Odoo, weclapp |
| Accounting | Lexware Office | DATEV, sevDesk, Xero |
| Mail and calendar | Gmail, IMAP/SMTP | Outlook, Google Calendar |
| Chat and knowledge | Slack | Microsoft Teams, Notion, Confluence |
| Shops | – | Shopify, WooCommerce, Shopware |

New processes will follow as well, such as quote to invoice, dunning, scheduling and reporting.

## Status and limits

A prototype with test data, not a finished product.

- **Tested with real systems:** Slack, Jira (reading, creating and changing tickets) and language models through AWS Bedrock.
- **Only tested against replicas so far:** Zammad, HubSpot, ERPNext, Lexware Office, Gmail, IMAP/SMTP and the phone.
- **Open:** a real phone call and tests with real accounts of the remaining systems.

## Run it yourself

You only need Git and Docker. Without further setup, a built-in test model answers, so there are no costs.

```powershell
git clone https://github.com/gianluca-schwekendiek/betriebsagent.git
cd betriebsagent
docker compose up -d --wait --build
docker compose run --rm dev test-logins
```

The interface then runs at https://localhost:8443. Sign-in, a first request and the local certificate are explained in [`docs/ENTWICKLUNG.md`](docs/ENTWICKLUNG.md) (German).

## Contact and rights

**Gian Luca Schwekendiek** · [GitHub profile](https://github.com/gianluca-schwekendiek)

© 2026 Gian Luca Schwekendiek. All rights reserved: you are welcome to read the code; using it requires my consent.
