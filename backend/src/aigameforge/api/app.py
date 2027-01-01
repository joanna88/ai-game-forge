"""Assembling the FastAPI application."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from aigameforge.api.error_handlers import register_error_handlers
from aigameforge.api.experiment_routes import router as experiment_router
from aigameforge.api.frontend import mount_frontend
from aigameforge.api.live_routes import router as live_router
from aigameforge.api.model_routes import router as model_router
from aigameforge.api.model_routes import total_memory
from aigameforge.api.routes import router
from aigameforge.api.security import RequestGuard, SessionManager
from aigameforge.composition import build_model_services, build_services
from aigameforge.config import Settings
from aigameforge.persistence.database import Database


def create_app(settings: Settings, sessions: SessionManager) -> FastAPI:
    """Create the application for the given settings.

    Args:
        settings: Application settings.
        sessions: Session manager holding the startup token.

    Returns:
        An application that migrates the database on startup and closes it at the end.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Start the services and close them when the application ends.

        Args:
            app: The FastAPI application.

        Yields:
            Nothing; the application handles requests until it is stopped.
        """
        database = Database(settings.database_path)
        models = build_model_services(settings)
        services = build_services(database, models.hub)
        try:
            database.migrate()
            services.manager.start()
            app.state.services = services
            app.state.database = database
            app.state.models = models
            # A container sees only the memory given to Docker, while models run outside it.
            app.state.total_memory = None if settings.in_container else total_memory()
            app.state.started_at = time.monotonic()
            yield
        finally:
            models.downloads.cancel()
            services.manager.close()
            services.matches.close()
            database.close()

    # Swagger docs load scripts from the internet, so they are turned off.
    app = FastAPI(title="AI Game Forge", lifespan=lifespan, openapi_url=None)
    app.state.sessions = sessions
    app.state.allowed_origins = settings.allowed_origins
    register_error_handlers(app)
    app.include_router(router)
    app.include_router(model_router)
    app.include_router(experiment_router)
    app.include_router(live_router)
    mount_frontend(app, settings.frontend_dir)
    app.add_middleware(
        RequestGuard,
        allowed_origins=settings.allowed_origins,
        max_bytes=settings.max_request_bytes,
    )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost", "[::1]"],
        www_redirect=False,
    )
    return app
