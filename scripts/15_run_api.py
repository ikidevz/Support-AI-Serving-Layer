"""15: run the retrieval API (uvicorn). Needs an active index version."""
import _bootstrap  # noqa: F401
import uvicorn

from src.api.app import create_app
from src.settings import load_settings

if __name__ == "__main__":
    s = load_settings()
    uvicorn.run(create_app(s), host=s.api_host, port=s.api_port)
