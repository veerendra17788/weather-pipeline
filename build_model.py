from config import DB_PATH, MODEL_SQL_PATH, setup_logging
import sqlite3, logging, sys

setup_logging()

logger = logging.getLogger('build_model')

def build_model():
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute('PRAGMA foreign_keys = ON;')

        with open(MODEL_SQL_PATH) as f:
            script = f.read()
        conn.executescript(script)
        logger.info("script execute successfully")
        return 0
    except Exception:
        logger.exception("script execution failed")
        return 1
    finally:
        conn.close()

if __name__ == '__main__':
    code = build_model()
    sys.exit(code)