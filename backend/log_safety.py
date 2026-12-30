"""Prevent one-use WebSocket credentials from entering Uvicorn logs."""
import logging
import re


class TicketRedaction(logging.Filter):
    def filter(self, record):
        record.msg = re.sub(r"([?&]ticket=)[^\s\"&]+", r"\1[REDACTED]", record.getMessage())
        record.args = ()
        return True


def install_ticket_redaction():
    for name in ("uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        if not any(isinstance(item, TicketRedaction) for item in logger.filters):
            logger.addFilter(TicketRedaction())
