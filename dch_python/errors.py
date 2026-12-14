import sys
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger("dch_python")

class DchError(Exception):
    """Base error for dch_python."""
    pass

def fatal(message: str):
    """Equivalent to Perl's fatal function."""
    logger.error(message)
    sys.exit(2)

def warn(message: str):
    """Equivalent to Perl's warn function."""
    logger.warning(message)

def error(message: str):
    """Logs an error level message."""
    logger.error(message)
