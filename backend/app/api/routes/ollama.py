"""Ollama discovery and model selection API endpoints.

Provides endpoints for:
- Discovering Ollama service and installed models
- Selecting the active model for the AI assistant
- Getting current Ollama status
- Refreshing model discovery
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.platform.auth import current_principal, Principal
from app.services.ollama_discovery_service import get_discovery_service

router = APIRouter(prefix="/ollama", tags=["ollama"])


@router.get("/status")
async def get_ollama_status(_: Principal = Depends(current_principal)) -> dict[str, Any]:
    """Get current Ollama service status and discovery information."""
    service = get_discovery_service()
    status = service.get_status()
    return status


@router.get("/models")
async def get_ollama_models(_: Principal = Depends(current_principal)) -> dict[str, Any]:
    """Get all discovered Ollama models.

    Returns:
        List of installed models with metadata.
    """
    service = get_discovery_service()
    if not service._discovered_models:
        # Auto-discover if not yet discovered
        await service.discover()
    return {
        "models": [m.to_dict() for m in service._discovered_models.values()],
        "count": len(service._discovered_models),
        "discovered_at": service._last_discovery_at,
    }


@router.get("/selected-model")
async def get_selected_model(_: Principal = Depends(current_principal)) -> dict[str, Any]:
    """Get the currently selected Ollama model.

    Returns:
        Selected model name and selection reason.
    """
    service = get_discovery_service()
    selected = service._selected_model
    if selected and selected in service._discovered_models:
        return {
            "selected": selected,
            "model": service._discovered_models[selected].to_dict(),
            "reason": service._selection_reason,
        }
    return {
        "selected": selected,
        "model": None,
        "reason": service._selection_reason or "No model selected",
    }


@router.put("/selected-model")
async def set_selected_model(
    request: dict[str, Any],
    _: Principal = Depends(current_principal),
) -> dict[str, Any]:
    """Manually select a specific Ollama model.

    Args:
        request: Request body with 'model_name' field.

    Returns:
        Selection result.
    """
    model_name = request.get("model_name")
    if not model_name:
        raise HTTPException(status_code=400, detail="model_name is required")
    service = get_discovery_service()
    result = service.select_model(model_name)
    if result["selected"] is None:
        raise HTTPException(status_code=400, detail=result["reason"])
    return result


@router.post("/refresh")
async def refresh_discovery(_: Principal = Depends(current_principal)) -> dict[str, Any]:
    """Force refresh of Ollama model discovery.

    Returns:
        Updated discovery result.
    """
    service = get_discovery_service()
    result = await service.discover(force=True)
    return result


@router.get("/loaded")
async def get_loaded_models(_: Principal = Depends(current_principal)) -> dict[str, Any]:
    """Get currently loaded models in Ollama.

    Returns:
        List of loaded models with memory usage.
    """
    service = get_discovery_service()
    return await service.get_loaded_models()
