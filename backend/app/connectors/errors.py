"""Errors of the connectors module. Messages never contain data from external systems."""


class ConnectorError(Exception):
    """Base class of all connector errors."""


class NotFoundError(ConnectorError):
    """The object does not exist in the external system."""


class InvalidRequestError(ConnectorError):
    """The pipeline or the external system rejected the operation or its parameters."""


class PipelineError(ConnectorError):
    """n8n or the external system failed, or the response is invalid."""


class WriteOutcomeUnknownError(PipelineError):
    """A write failed after it may have been executed. Check the external system, never retry."""
