from pathlib import Path

from fastapi_startkit import Application
from fastapi_startkit.fastapi.providers.fastapi_provider import FastAPIProvider

from routes.api import api

application = Application(base_path=str(Path(__file__).resolve().parent.parent),
                          providers=[FastAPIProvider])
application.fastapi.include_router(api)
