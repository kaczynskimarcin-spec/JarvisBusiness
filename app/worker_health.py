import time

from app.config import get_settings
from app.db import build_engine, check_ready
from app.worker import HEARTBEAT


def main():
    engine = build_engine(get_settings())
    try:
        if not HEARTBEAT.exists() or time.time() - HEARTBEAT.stat().st_mtime > 30:
            raise RuntimeError("Worker heartbeat stale")
        check_ready(engine)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
