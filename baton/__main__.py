"""python -m baton  ->  http://localhost:8000"""

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run("baton.server:app", host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
