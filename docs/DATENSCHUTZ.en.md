# Data protection and compliance

As of 13 December 2026 · [Deutsche Version](DATENSCHUTZ.md)

This document describes how Betriebsagent handles personal data and which rules for AI it follows. It is a technical description of the prototype, not legal advice.

## Scope

- **Phase 1 is a prototype with test data.** Code, tests, seeds and logs contain no real customer or employee data; connected systems are replicas or test accounts.
- **The only exception:** the agent's own mailbox (decision 0060). Its mails never get into code, tests, seeds, logs or the CI.

## Where data is processed

| Place | Purpose |
| --- | --- |
| Own server at Hetzner in Germany | application, database, pipelines |
| AWS Bedrock in the EU (EU inference profiles, Frankfurt) | language models and embeddings (decision 0052) |
| Google Vertex AI, endpoint `eu` | Claude models as a second provider (decision 0062) |
| Slack | chat channel, the users' messages |
| sipgate Flow | speech to text on the phone; the transcript is stored, no audio |

- According to AWS, Bedrock does not pass prompts and answers to the model providers; according to Google, Vertex AI does not store prompts of these models for abuse monitoring and does not train on them.
- Prompts contain only the data of the case at hand.
- Logs contain IDs and codes, no content.

## Personal data and erasure

Which data lives where and how it is erased is shown in the table in [operations and security, section 7.2](architecture/04-betrieb-und-sicherheit.md) (German). In short:

- **Accounts, conversations, cases, approvals:** in the app database, export and erasure per person.
- **Calls:** the phone number only as an HMAC, never in plain text; a transcript only after consent.
- **Mails of the mailbox:** in the knowledge base and in cases; export and erasure per sender.
- **Contacts:** the level per mail address (decision 0063); export and erasure per address.
- **History (`case_events`):** IDs and codes only, append-only.

**Rights of data subjects** (commands in [CLAUDE.md](../CLAUDE.md)):
- Access and erasure per mail address, phone number or name of an assignee: `python -m app.privacy.cli export-person` and `delete-person`.
- **Retention periods** for closed cases, article versions, the settings history and mail cases; admins set them on the settings page or by command; they start switched off (decision 0049).

## Transparency

- **Every channel says at the first interaction at the latest that an AI answers.**
- **Phone:** announcement in the order greeting, AI notice, reference to the privacy page, consent question. Without consent a human takes over and nothing is stored.
- **Callers and senders of mails** count as external: the AI uses only public knowledge for them, for confirmed contacts also their own cases (decision 0063).
- The AI's reasoning is marked as unchecked in every approval; values the AI read from an invoice as well.

## Human oversight

- **Every write to another system needs a human's approval.** The approval shows all values beforehand, and every action runs at most once.
- Every step is in the case history: request, model call, proposal, decision, execution.
- **Workflows that decide about personnel or creditworthiness are not built.** They belong to the high-risk area of the EU AI Act.
- Daily limits per person, sender and phone number and a cost limit per day bound the use (decisions 0032, 0064).

## Technical and organisational measures

- **Access:** sign-in with password and a second factor (TOTP); roles and areas per person; the rights filter of the knowledge search is part of the database query.
- **Transport:** HTTPS with HSTS; models and services over encrypted connections.
- **Separation:** separate database roles, an internal network for the database and the mock systems, files of unknown origin only in a sandbox without network (gVisor).
- **Secrets:** never in the repository; credentials for other systems only in n8n; on the server short-lived sign-ins at AWS and Google instead of long-lived keys.
- **Maintenance:** automatic security updates of the server and of Docker; dependencies and images checked for known vulnerabilities on every push.
- **Traceability:** every decision with reasons and alternatives in [`docs/decisions/`](decisions), every acceptance with command and result in [`NACHWEISE.md`](NACHWEISE.md) (German).

## To be settled before real operation

- Data processing agreements with the providers (Hetzner, AWS, Google, Slack, sipgate).
- A data protection impact assessment for the channels with customer data.
- Retention periods per kind of data and for backups, which are set up for real operation only.
- Whether user IDs may stay in the history and which values the export has to contain (decision 0024).
- The privacy page the phone announcement refers to.
