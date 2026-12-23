# ===----------------------------------------------------------------------=== #
#
# This source file is part of the S.O.K open source project
#
# Copyright (c) 2026 Opale
# Licensed under the MIT License
#
# See LICENSE for license information
#
# ===----------------------------------------------------------------------=== #
"""GET /api/health: the health check of Docker, without login. An app reads
there, before it is linked, whether it can talk to this server (app_api)."""

from fastapi import APIRouter, Request

from sok.__version__ import __version__
from sok.server.phones import APP_API

router = APIRouter(prefix="/api")


@router.get("/health")
def health(request: Request) -> dict:
    """Answers once the database is open."""
    return {
        "status": "ok",
        "version": __version__,
        "db": request.app.state.db.version,
        "app_api": APP_API,
    }
