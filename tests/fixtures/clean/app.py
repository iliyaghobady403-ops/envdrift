import os
DB = os.environ["DATABASE_URL"]
SECRET = os.getenv("SESSION_SECRET")
PORT = int(os.getenv("PORT", "8000"))
