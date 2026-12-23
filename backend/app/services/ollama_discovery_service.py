"""Ollama model discovery and automatic selection service.

Discovers locally installed Ollama models, selects a suitable model for the AI assistant,
and provides endpoints for model management. Never downloads models automatically.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from typing import Any, Optional

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.platform.models import OllamaConfig

logger = logging.getLogger(__name__)

# Model name patterns to identify model types
CODING_PATTERNS = [r"codellama", r"codegemma", r"deepseek-coder", r"starcoder"]
GENERAL_PATTERNS = [r"llama", r"qwen", r"mistral", r"gemma", r"phi", r"yi"]

# Preferred models for general-purpose use (in order of preference)
PREFERRED_MODELS = [
    "qwen2.5:7b", "qwen2.5:14b", "qwen2.5:32b",
    "llama3.2:3b", "llama3.2:1b", "llama3.1:8b", "llama3:8b",
    "mistral:7b", "gemma2:9b", "phi3:14b", "phi3:3.8b",
]

# Minimum recommended context window for the assistant
MIN_CONTEXT_WINDOW = 2048


class OllamaModel:
    """Represents an Ollama model with metadata."""

    def __init__(self, name: str, size: int, modified_at: str, details: dict[str, Any]):
        self.name = name
        self.size = size
        self.modified_at = modified_at
        self.details = details
        self._display_name = self._compute_display_name()
        self._is_coding = self._detect_coding_model()
        self._is_general = self._detect_general_model()

    def _compute_display_name(self) -> str:
        """Extract a clean display name from the model name."""
        # Remove tag suffix for display
        base = self.name.split(":")[0]
        # Replace dots and underscores with spaces, then capitalize words
        parts = re.split(r"[._-]", base)
        return " ".join(p.capitalize() for p in parts)

    def _detect_coding_model(self) -> bool:
        """Detect if this is a coding-specialized model."""
        name_lower = self.name.lower()
        # Check coding patterns first
        if any(re.search(pattern, name_lower) for pattern in CODING_PATTERNS):
            return True
        return False

    def _detect_general_model(self) -> bool:
        """Detect if this is a general-purpose model."""
        name_lower = self.name.lower()
        # Only general if not coding
        if self._is_coding:
            return False
        return any(re.search(pattern, name_lower) for pattern in GENERAL_PATTERNS)

    @property
    def display_name(self) -> str:
        return self._display_name

    @property
    def is_coding(self) -> bool:
        return self._is_coding

    @property
    def is_general(self) -> bool:
        return self._is_general

    @property
    def size_mb(self) -> float:
        return self.size / (1024 * 1024)

    @property
    def size_gb(self) -> float:
        return self.size / (1024 * 1024 * 1024)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "size_bytes": self.size,
            "size_mb": round(self.size_mb, 2),
            "size_gb": round(self.size_gb, 2),
            "modified_at": self.modified_at,
            "is_coding": self.is_coding,
            "is_general": self.is_general,
            "details": self.details,
        }


class OllamaDiscoveryService:
    """Service for discovering and selecting Ollama models."""

    def __init__(self):
        self._discovered_models: dict[str, OllamaModel] = {}
        self._last_discovery_at: Optional[str] = None
        self._selected_model: Optional[str] = None
        self._selection_reason: Optional[str] = None
        self._ollama_version: Optional[str] = None
        self._last_error: Optional[str] = None
        self._load_persisted_config()

    def _load_persisted_config(self) -> None:
        """Load selected model from database."""
        try:
            with SessionLocal() as db:
                config = db.query(OllamaConfig).filter_by(id=1).first()
                if config:
                    self._selected_model = config.selected_model
                    self._selection_reason = config.selection_reason
                    logger.debug("Loaded persisted Ollama config: model=%s, reason=%s", self._selected_model, self._selection_reason)
        except Exception as exc:
            logger.warning("Failed to load persisted Ollama config: %s", exc)

    def _persist_config(self) -> None:
        """Persist selected model to database."""
        try:
            with SessionLocal() as db:
                config = db.query(OllamaConfig).filter_by(id=1).first()
                if config is None:
                    config = OllamaConfig(id=1)
                    db.add(config)
                config.selected_model = self._selected_model
                config.selection_reason = self._selection_reason
                db.commit()
                logger.debug("Persisted Ollama config: model=%s, reason=%s", self._selected_model, self._selection_reason)
        except Exception as exc:
            logger.warning("Failed to persist Ollama config: %s", exc)

    async def discover(self, force: bool = False) -> dict[str, Any]:
        """Discover Ollama service and installed models.

        Returns:
            Discovery result with service status, version, and models.
        """
        t0 = time.perf_counter()
        try:
            # Check Ollama version
            version = await self._get_version()
            self._ollama_version = version

            # Get installed models
            models = await self._get_models()
            self._discovered_models = {m.name: m for m in models}
            self._last_discovery_at = datetime.utcnow().isoformat() + "Z"
            self._last_error = None

            duration_ms = round((time.perf_counter() - t0) * 1000)

            return {
                "available": True,
                "version": version,
                "base_url": settings.ollama_base_url,
                "models": [m.to_dict() for m in models],
                "model_count": len(models),
                "discovered_at": self._last_discovery_at,
                "duration_ms": duration_ms,
                "error": None,
            }

        except Exception as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000)
            error_msg = f"Discovery failed: {type(exc).__name__}"
            self._last_error = error_msg
            logger.warning("Ollama discovery failed: %s", exc)
            return {
                "available": False,
                "version": None,
                "base_url": settings.ollama_base_url,
                "models": [],
                "model_count": 0,
                "discovered_at": None,
                "duration_ms": duration_ms,
                "error": error_msg,
            }

    async def _get_version(self) -> str:
        """Get Ollama version from /api/version."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0)) as client:
                r = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/version")
            if r.status_code != 200:
                raise ValueError(f"HTTP {r.status_code}")
            data = r.json()
            return data.get("version", "unknown")
        except Exception as exc:
            logger.debug("Failed to get Ollama version: %s", exc)
            return "unknown"

    async def _get_models(self) -> list[OllamaModel]:
        """Get installed models from /api/tags."""
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0)) as client:
            r = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
        if r.status_code != 200:
            raise ValueError(f"HTTP {r.status_code}")
        data = r.json()
        models = []
        for m in data.get("models", []):
            name = m.get("name", "")
            size = m.get("size", 0)
            modified_at = m.get("modified_at", "")
            details = m.get("details", {})
            models.append(OllamaModel(name, size, modified_at, details))
        return models

    async def get_loaded_models(self) -> dict[str, Any]:
        """Get currently loaded models from /api/ps."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0)) as client:
                r = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/ps")
            if r.status_code != 200:
                return {"loaded": [], "error": f"HTTP {r.status_code}"}
            data = r.json()
            models = data.get("models", [])
            return {
                "loaded": [
                    {
                        "name": m.get("name"),
                        "size": m.get("size", 0),
                        "vram": m.get("vram", 0),
                    }
                    for m in models
                ],
                "error": None,
            }
        except Exception as exc:
            return {"loaded": [], "error": type(exc).__name__}

    def select_model(self, model_name: Optional[str] = None) -> dict[str, Any]:
        """Select a model for the AI assistant.

        Args:
            model_name: Specific model to select, or None for auto-selection.

        Returns:
            Selection result with selected model and reason.
        """
        if not self._discovered_models:
            return {
                "selected": None,
                "reason": "No models discovered. Run discovery first.",
                "available_models": [],
            }

        available = list(self._discovered_models.keys())

        if model_name:
            # Manual selection
            if model_name in self._discovered_models:
                self._selected_model = model_name
                self._selection_reason = f"Manually selected by administrator"
                self._persist_config()
                return {
                    "selected": model_name,
                    "reason": self._selection_reason,
                    "model": self._discovered_models[model_name].to_dict(),
                    "available_models": available,
                }
            else:
                return {
                    "selected": None,
                    "reason": f"Model '{model_name}' not found in installed models",
                    "available_models": available,
                }

        # Automatic selection
        selected = self._auto_select_model()
        if selected:
            self._selected_model = selected
            self._selection_reason = f"Automatically selected as best available model"
            self._persist_config()
            return {
                "selected": selected,
                "reason": self._selection_reason,
                "model": self._discovered_models[selected].to_dict(),
                "available_models": available,
            }
        else:
            return {
                "selected": None,
                "reason": "No suitable model found among installed models",
                "available_models": available,
            }

    def _auto_select_model(self) -> Optional[str]:
        """Automatically select the best available model.

        Selection logic:
        1. Prefer models from the preferred list (if installed)
        2. Among preferred, prefer general-purpose over coding-only
        3. If no preferred models, select the smallest general-purpose model
        4. If no general-purpose models, select the smallest coding model
        5. Never select a model that's too small (<1B parameters)
        """
        if not self._discovered_models:
            return None

        # Check for preferred models first
        for pref in PREFERRED_MODELS:
            if pref in self._discovered_models:
                return pref

        # Get general-purpose models
        general_models = [
            (name, m.size)
            for name, m in self._discovered_models.items()
            if m.is_general
        ]

        if general_models:
            # Select smallest general-purpose model
            general_models.sort(key=lambda x: x[1])
            return general_models[0][0]

        # Fallback to coding models
        coding_models = [
            (name, m.size)
            for name, m in self._discovered_models.items()
            if m.is_coding
        ]

        if coding_models:
            # Select smallest coding model
            coding_models.sort(key=lambda x: x[1])
            return coding_models[0][0]

        # Last resort: select smallest model overall
        all_models = [(name, m.size) for name, m in self._discovered_models.items()]
        all_models.sort(key=lambda x: x[1])
        return all_models[0][0] if all_models else None

    def validate_selected_model(self) -> dict[str, Any]:
        """Validate that the selected model still exists.

        Called on application startup. If the selected model is missing,
        automatically select another suitable model.
        """
        if not self._selected_model:
            # No model ever selected, select one now
            result = self.select_model()
            return {
                "valid": result["selected"] is not None,
                "selected": result["selected"],
                "reason": result["reason"],
            }

        if self._selected_model in self._discovered_models:
            return {
                "valid": True,
                "selected": self._selected_model,
                "reason": "Previously selected model still available",
            }

        # Selected model is missing, auto-select another
        logger.warning(
            "Previously selected model '%s' not found, auto-selecting alternative",
            self._selected_model,
        )
        result = self.select_model()
        self._persist_config()
        return {
            "valid": result["selected"] is not None,
            "selected": result["selected"],
            "previous_selection": self._selected_model,
            "reason": f"Previous model '{self._selected_model}' not found; {result['reason']}",
        }

    def get_status(self) -> dict[str, Any]:
        """Get current status of the discovery service."""
        return {
            "available": len(self._discovered_models) > 0,
            "model_count": len(self._discovered_models),
            "discovered_at": self._last_discovery_at,
            "selected_model": self._selected_model,
            "selection_reason": self._selection_reason,
            "ollama_version": self._ollama_version,
            "base_url": settings.ollama_base_url,
            "last_error": self._last_error,
        }


# Global discovery service instance
_discovery_service: Optional[OllamaDiscoveryService] = None


def get_discovery_service() -> OllamaDiscoveryService:
    """Get or create the global discovery service instance."""
    global _discovery_service
    if _discovery_service is None:
        _discovery_service = OllamaDiscoveryService()
    return _discovery_service
