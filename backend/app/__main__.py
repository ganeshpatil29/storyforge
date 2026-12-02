import uvicorn

from .main import app
from .settings import settings

config = uvicorn.Config(app, host=settings.host, port=settings.port, timeout_graceful_shutdown=30)
server = uvicorn.Server(config)
app.state.uvicorn_server = server
server.run()
