import logging
import sys
import json
from datetime import datetime

class StructuredMessage:
    def __init__(self, message, **kwargs):
        self.message = message
        self.kwargs = kwargs

    def __str__(self):
        return json.dumps({
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "message": self.message,
            **self.kwargs
        })

_m = StructuredMessage

class StructuredLogger(logging.LoggerAdapter):
    def log(self, level, msg, *args, **kwargs):
        if self.isEnabledFor(level):
            extra = kwargs.pop("extra", {})
            msg, kwargs = self.process(msg, kwargs)
            structured_msg = {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "level": logging.getLevelName(level),
                "message": msg,
                **extra
            }
            # Print as JSON string
            # ensure_ascii=False so emojis render in terminal output
            print(json.dumps(structured_msg, ensure_ascii=False), file=sys.stdout)

# Simple setup for structured logging
logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
base_logger = logging.getLogger("ingestion")
base_logger.setLevel(logging.INFO)

logger = StructuredLogger(base_logger, {})
