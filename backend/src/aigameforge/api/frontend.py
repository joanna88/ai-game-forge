"""Serving the built web page."""

from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles


def mount_frontend(app: FastAPI, directory: Path) -> None:
    """Add the web page if it has been built.

    Paths without a file, such as `/experiments`, return `index.html`, because the
    frontend picks the view. Unknown `/api/...` paths still return 404.

    Args:
        app: The FastAPI application.
        directory: Directory with the built page.
    """
    index = directory / "index.html"
    if not index.is_file():
        return
    app.mount("/assets", StaticFiles(directory=directory / "assets", check_dir=False))

    @app.get("/{path:path}", include_in_schema=False)
    def _page(path: str) -> FileResponse:
        """Return the web page for every address outside the API.

        Args:
            path: Requested path.

        Returns:
            The main file of the page.

        Raises:
            HTTPException: When the address belongs to the API.
        """
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(index)
