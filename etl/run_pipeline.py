"""
run_pipeline.py
----------------
Orchestrates the full incremental Sales ETL pipeline:
    1. EXTRACT  -> incremental pull from SQLite source (watermark-based)
    2. TRANSFORM -> clean, validate (DQ checks), reshape
    3. LOAD      -> SCD Type 2 upserts + incremental fact inserts
    4. WATERMARK -> update last loaded timestamps

Usage:
    python etl/run_pipeline.py
"""

import logging
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from extract   import extract
from transform import transform
from load      import load

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "etl_pipeline.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)


def main():
    start = time.time()
    logger.info("===== Sales ETL Pipeline started =====")

    try:
        logger.info("Step 1/3: Extracting (incremental)...")
        raw = extract()

        logger.info("Step 2/3: Transforming + DQ checks...")
        transformed = transform(raw)

        logger.info("Step 3/3: Loading (SCD Type 2 + incremental fact)...")
        load(transformed)

        elapsed = round(time.time() - start, 2)
        logger.info("===== Pipeline completed successfully in %ss =====", elapsed)

    except Exception:
        logger.exception("Pipeline failed")
        raise


if __name__ == "__main__":
    main()
