"""External systems that have pipelines in n8n."""

from typing import Literal

SourceSystem = Literal[
    "mock-crm",
    "mock-erp",
    "mock-accounting",
    "mock-tickets",
    "mock-mail",
    "jira",
    "zammad",
    # Only as connected systems, from templates (decision 0055).
    "hubspot",
    "erpnext",
    "lexware",
    "gmail",
    # A mailbox at GMX, WEB.DE, IONOS or STRATO through mail-bridge (decision 0061).
    "imap",
]
