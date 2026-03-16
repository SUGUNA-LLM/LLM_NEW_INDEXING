import logging
import sys

# Centralized logging setup
logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s"
)

logger = logging.getLogger("fintax")
logger.setLevel(logging.INFO)
