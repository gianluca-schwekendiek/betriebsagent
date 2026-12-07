"""External systems that have pipelines in n8n."""

from typing import Literal

SourceSystem = Literal[
    "mock-crm", "mock-erp", "mock-accounting", "mock-tickets", "mock-mail", "jira", "zammad"
]
