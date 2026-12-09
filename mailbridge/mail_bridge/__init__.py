"""Mail adapter between n8n and IMAP/SMTP mailboxes (decision 0061).

n8n calls it over HTTP with the mailbox's address and password as Basic Auth; the adapter keeps
them only for the request. It stores nothing and logs no address, header or content.
"""
