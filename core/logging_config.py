import logging


def setup_logging(level: int = logging.INFO) -> None:
    """Configure logging. Never log OCR text, images or credentials at INFO."""
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
