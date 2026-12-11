# utils/db_util.py

from enum import Enum
from sqlalchemy import select
import asyncpg
import os
from fastapi.logger import logger
from config.database import AsyncSessionLocal
from loguru import logger

pool: asyncpg.Pool = None


def normalize_for_json(obj):
    if isinstance(obj, dict):
        return {k: normalize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [normalize_for_json(v) for v in obj]
    if isinstance(obj, Enum):
        return obj.value
    return obj
