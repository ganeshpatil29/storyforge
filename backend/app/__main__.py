import uvicorn

from .settings import settings

uvicorn.run("app.main:app", host=settings.host, port=settings.port)
