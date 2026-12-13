import os

OPENAI_API_KEY = os.environ["OPENAI_API_KEY"]
LOG_LEVEL = os.getenv("LOG_LEVEL", "info")
REDIS_URL = os.environ.get("REDIS_URL")
