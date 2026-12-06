from extract import extract_all
import logging
from config import setup_logging, cities
from load import load_data
import sys

setup_logging()
logger = logging.getLogger("run_pipeline")


if __name__ == "__main__":
    code = 0
    try: 
        failed = extract_all(cities)
        if len(failed) != 0:
            code = 1
            for name in failed:
                logger.error(f"extract failed for {name}")
        cnt = load_data() #tansform layer will call internally
        if(cnt > 0):
            code = 1
            logger.error(f"{cnt} file(s) failed")
    except Exception:
        logger.exception("pipeline crashed")
        code = 2
    logger.info(f"exit code {code}")
    sys.exit(code)
