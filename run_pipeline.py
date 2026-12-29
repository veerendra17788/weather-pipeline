from extract import extract_all
import logging
from config import setup_logging
from geocode import geocode_cities, load_resolved
from load import load_data
from build_model import build_model
from fill_model import build_all
import sys

setup_logging()
logger = logging.getLogger("run_pipeline")


if __name__ == "__main__":
    code = 0
    try: 
        # look up any NEW city in cities.csv (a city that is already known costs no API call).
        # If a lookup fails, we still extract the cities we know, but the exit code will be 1.
        if geocode_cities() != 0:
            code = 1
        failed = extract_all(list(load_resolved().values()))
        if len(failed) != 0:
            code = 1
            for name in failed:
                logger.error(f"extract failed for {name}")
        cnt = load_data() #tansform layer will call internally
        if(cnt > 0):
            code = 1
            logger.error(f"{cnt} file(s) failed")
        # Refresh the star schema from the weather table: create the tables if they do not exist
        # yet (safe to repeat), then fill the dimensions and the fact table.
        if build_model() != 0 or build_all() != 0:
            code = 1
            logger.error("refreshing the star schema failed")
    except Exception:
        logger.exception("pipeline crashed")
        code = 2
    logger.info(f"exit code {code}")
    sys.exit(code)
