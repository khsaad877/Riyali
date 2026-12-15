"""Vercel Python serverless entrypoint for Riyali API."""

import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from riyali.db import init_db
from riyali.server import RiyaliRequestHandler

DB_PATH = "/tmp/riyali.db"
RECEIPTS_DIR = "/tmp/receipts"
STATIC_DIR = os.path.join(ROOT_DIR, "static")

init_db(DB_PATH)
os.makedirs(RECEIPTS_DIR, exist_ok=True)


class _ServerConfig:
    db_path = DB_PATH
    static_dir = STATIC_DIR
    receipts_dir = RECEIPTS_DIR


class handler(RiyaliRequestHandler):
    """Vercel BaseHTTPRequestHandler entrypoint."""

    def setup(self) -> None:
        self.server = _ServerConfig()
        super().setup()
