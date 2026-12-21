import json
import logging
from datetime import UTC, datetime


class JsonFormatter(logging.Formatter):
    def format(self, record):
        # Deliberately omit arbitrary messages, exception strings and request payloads.
        return json.dumps(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "event": getattr(record, "event", "application_event"),
                "job_id": getattr(record, "job_id", None),
                "error_type": getattr(record, "error_type", None),
            }
        )


def configure_logging(level="INFO"):
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
