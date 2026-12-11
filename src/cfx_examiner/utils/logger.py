# import logging
# import sys
# from pathlib import Path

# from loguru import logger

# _initialized = False


# class InterceptHandler(logging.Handler):
#     def emit(self, record: logging.LogRecord) -> None:
#         try:
#             level = logger.level(record.levelname).name
#         except ValueError:
#             level = record.levelno

#         frame = logging.currentframe()
#         depth = 2
#         this_file = __file__
#         while frame:
#             filename = frame.f_code.co_filename
#             if filename == logging.__file__ or filename == this_file:
#                 frame = frame.f_back
#                 depth += 1
#             else:
#                 break

#         logger.opt(depth=depth, exception=record.exc_info).log(
#             level, record.getMessage()
#         )


# def setup_logging(log_path: str | Path = "logs") -> None:
#     global _initialized
#     if _initialized:
#         return
#     _initialized = True

#     log_dir = Path(log_path)
#     log_dir.mkdir(parents=True, exist_ok=True)

#     logger.level("DEBUG", color="<blue>")
#     logger.level("INFO", color="<fg #EDEDED>")
#     logger.level("WARNING", color="<yellow>")
#     logger.level("ERROR", color="<red>")
#     logger.level("CRITICAL", color="<red>")

#     logger.remove()
#     logger.add(
#         sys.stdout,
#         level="INFO",
#         colorize=True,
#         format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <7}</level> | <cyan>{name}:{function}:{line}</cyan> - {message}",
#         enqueue=True,
#     )
#     logger.add(
#         log_dir / "info_{time:YYYY-MM-DD}.log",
#         rotation="00:00",
#         retention="7 days",
#         encoding="utf-8",
#         level="INFO",
#         enqueue=True,
#         backtrace=True,
#     )
#     logger.add(
#         log_dir / "error_{time:YYYY-MM-DD}.log",
#         rotation="00:00",
#         retention="7 days",
#         encoding="utf-8",
#         level="ERROR",
#         enqueue=True,
#         backtrace=True,
#     )

#     logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)

#     for logger_name in (
#             "uvicorn",
#             "uvicorn.error",
#             "uvicorn.access",
#             "fastapi",
#     ):
#         _logger = logging.getLogger(logger_name)
#         _logger.handlers = [InterceptHandler()]
#         _logger.propagate = False

#     for logger_name in (
#             "httpx",
#             "httpcore",
#     ):
#         logging.getLogger(logger_name).setLevel(logging.INFO)


import logging
import os
import sys

from loguru import logger


def setup_logging():
    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    logger.remove()
    logger.add(
        sys.stdout,
        level=log_level,
        format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {name}:{function}:{line} - {message}",
    )
    logger.add(
        "logs/app_{time:YYYY-MM-DD}.log",
        level=log_level,
        rotation="00:00",
        retention="7 days",
        encoding="utf-8",
    )

    class InterceptHandler(logging.Handler):
        def emit(self, record):
            try:
                level = logger.level(record.levelname).name
            except ValueError:
                level = record.levelno

            logger.log(level, record.getMessage())

    root_logger = logging.getLogger()
    root_logger.handlers = [InterceptHandler()]
    root_logger.setLevel(getattr(logging, log_level, logging.DEBUG))

    # Route Uvicorn messages through the root logger.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True

    for noisy_name in ("httpx", "httpcore", "openai", "urllib3"):
        noisy_logger = logging.getLogger(noisy_name)
        noisy_logger.handlers = []
        noisy_logger.propagate = False
        noisy_logger.setLevel(logging.WARNING)
