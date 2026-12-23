"""Unit tests for Ollama discovery and model selection service."""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.ollama_discovery_service import (
    OllamaDiscoveryService,
    OllamaModel,
    get_discovery_service,
)


@pytest.fixture
def discovery_service():
    """Create a fresh discovery service instance for each test."""
    # Reset global instance
    import app.services.ollama_discovery_service as ods_module
    ods_module._discovery_service = None
    # Mock the database persistence to avoid hitting the actual database
    service = OllamaDiscoveryService()
    # Override persistence methods to do nothing during tests
    service._persist_config = lambda: None
    return service


class TestOllamaModel:
    """Tests for OllamaModel class."""

    def test_display_name_extraction(self):
        """Test that display names are extracted correctly."""
        model = OllamaModel(
            "llama3.2:3b",
            2000000000,
            "2024-01-01T00:00:00Z",
            {"parameter_size": "3B"},
        )
        assert model.display_name == "Llama3 2"

    def test_coding_model_detection(self):
        """Test that coding models are detected correctly."""
        model = OllamaModel(
            "codellama:7b",
            4000000000,
            "2024-01-01T00:00:00Z",
            {"parameter_size": "7B"},
        )
        assert model.is_coding is True
        # Coding models should not be marked as general (since coding pattern matches)
        assert model.is_general is False

    def test_general_model_detection(self):
        """Test that general models are detected correctly."""
        model = OllamaModel(
            "llama3:8b",
            4500000000,
            "2024-01-01T00:00:00Z",
            {"parameter_size": "8B"},
        )
        assert model.is_coding is False
        assert model.is_general is True

    def test_size_conversions(self):
        """Test size conversion methods."""
        model = OllamaModel(
            "qwen2.5:7b",
            4200000000,
            "2024-01-01T00:00:00Z",
            {"parameter_size": "7B"},
        )
        assert model.size_mb == pytest.approx(4005.43, abs=0.01)
        assert model.size_gb == pytest.approx(3.91, abs=0.01)

    def test_to_dict(self):
        """Test model serialization to dict."""
        model = OllamaModel(
            "llama3:8b",
            4500000000,
            "2024-01-01T00:00:00Z",
            {"parameter_size": "8B"},
        )
        d = model.to_dict()
        assert d["name"] == "llama3:8b"
        assert d["display_name"] == "Llama3"
        assert d["size_bytes"] == 4500000000
        assert d["is_coding"] is False
        assert d["is_general"] is True


class TestOllamaDiscoveryService:
    """Tests for OllamaDiscoveryService."""

    @pytest.mark.asyncio
    async def test_discover_success(self, discovery_service):
        """Test successful Ollama discovery."""
        with patch("httpx.AsyncClient") as mock_client_class:
            # Mock version response
            mock_version_response = MagicMock()
            mock_version_response.status_code = 200
            mock_version_response.json.return_value = {"version": "0.5.7"}

            # Mock tags response
            mock_tags_response = MagicMock()
            mock_tags_response.status_code = 200
            mock_tags_response.json.return_value = {
                "models": [
                    {
                        "name": "llama3.2:3b",
                        "size": 2000000000,
                        "modified_at": "2024-01-01T00:00:00Z",
                        "details": {"parameter_size": "3B"},
                    },
                    {
                        "name": "qwen2.5:7b",
                        "size": 4200000000,
                        "modified_at": "2024-01-01T00:00:00Z",
                        "details": {"parameter_size": "7B"},
                    },
                ]
            }

            # Setup async client mock
            mock_client = AsyncMock()
            mock_client.get.side_effect = [mock_version_response, mock_tags_response]
            mock_client_class.return_value.__aenter__.return_value = mock_client

            result = await discovery_service.discover()

            assert result["available"] is True
            assert result["version"] == "0.5.7"
            assert result["model_count"] == 2
            assert len(result["models"]) == 2
            assert result["error"] is None

    @pytest.mark.asyncio
    async def test_discover_service_unavailable(self, discovery_service):
        """Test discovery when Ollama service is unavailable."""
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.get.side_effect = Exception("Connection refused")
            mock_client_class.return_value.__aenter__.return_value = mock_client

            result = await discovery_service.discover()

            assert result["available"] is False
            assert result["version"] is None
            assert result["model_count"] == 0
            assert result["error"] is not None

    @pytest.mark.asyncio
    async def test_get_loaded_models(self, discovery_service):
        """Test getting currently loaded models."""
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "models": [
                    {"name": "llama3.2:3b", "size": 2000000000, "vram": 2147483648},
                ]
            }

            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client

            result = await discovery_service.get_loaded_models()

            assert result["loaded"] is not None
            assert len(result["loaded"]) == 1
            assert result["loaded"][0]["name"] == "llama3.2:3b"
            assert result["error"] is None

    def test_auto_select_model_preferred(self, discovery_service):
        """Test automatic selection with preferred models available."""
        # Simulate discovered models
        discovery_service._discovered_models = {
            "llama3.2:3b": OllamaModel(
                "llama3.2:3b",
                2000000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "3B"},
            ),
            "qwen2.5:7b": OllamaModel(
                "qwen2.5:7b",
                4200000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "7B"},
            ),
        }

        result = discovery_service.select_model()
        assert result["selected"] == "qwen2.5:7b"  # Preferred over llama3.2
        assert "Automatically selected" in result["reason"]

    def test_auto_select_model_general_over_coding(self, discovery_service):
        """Test that general models are preferred over coding models."""
        discovery_service._discovered_models = {
            "codellama:7b": OllamaModel(
                "codellama:7b",
                4000000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "7B"},
            ),
            "llama3:8b": OllamaModel(
                "llama3:8b",
                4500000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "8B"},
            ),
        }

        result = discovery_service.select_model()
        assert result["selected"] == "llama3:8b"  # General preferred over coding

    def test_manual_model_selection(self, discovery_service):
        """Test manual model selection."""
        discovery_service._discovered_models = {
            "llama3.2:3b": OllamaModel(
                "llama3.2:3b",
                2000000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "3B"},
            ),
            "qwen2.5:7b": OllamaModel(
                "qwen2.5:7b",
                4200000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "7B"},
            ),
        }

        result = discovery_service.select_model("llama3.2:3b")
        assert result["selected"] == "llama3.2:3b"
        assert "Manually selected" in result["reason"]

    def test_manual_selection_invalid_model(self, discovery_service):
        """Test manual selection with invalid model name."""
        discovery_service._discovered_models = {
            "llama3.2:3b": OllamaModel(
                "llama3.2:3b",
                2000000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "3B"},
            ),
        }

        result = discovery_service.select_model("nonexistent:7b")
        assert result["selected"] is None
        assert "not found" in result["reason"]

    def test_validate_selected_model_still_exists(self, discovery_service):
        """Test validation when selected model still exists."""
        discovery_service._discovered_models = {
            "llama3.2:3b": OllamaModel(
                "llama3.2:3b",
                2000000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "3B"},
            ),
        }
        discovery_service._selected_model = "llama3.2:3b"

        result = discovery_service.validate_selected_model()
        assert result["valid"] is True
        assert result["selected"] == "llama3.2:3b"

    def test_validate_selected_model_missing(self, discovery_service):
        """Test validation when selected model is missing."""
        discovery_service._discovered_models = {
            "llama3.2:3b": OllamaModel(
                "llama3.2:3b",
                2000000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "3B"},
            ),
        }
        discovery_service._selected_model = "old-model:7b"

        result = discovery_service.validate_selected_model()
        # The function returns a dict with 'valid', 'selected', 'reason' keys
        # When the selected model is missing, it auto-selects a new one
        assert result["selected"] == "llama3.2:3b"  # Auto-selected alternative
        assert "not found" in result["reason"]

    def test_get_status(self, discovery_service):
        """Test getting service status."""
        discovery_service._discovered_models = {
            "llama3.2:3b": OllamaModel(
                "llama3.2:3b",
                2000000000,
                "2024-01-01T00:00:00Z",
                {"parameter_size": "3B"},
            ),
        }
        discovery_service._selected_model = "llama3.2:3b"
        discovery_service._selection_reason = "Auto-selected"
        discovery_service._ollama_version = "0.5.7"

        status = discovery_service.get_status()
        assert status["available"] is True
        assert status["model_count"] == 1
        assert status["selected_model"] == "llama3.2:3b"
        assert status["selection_reason"] == "Auto-selected"
        assert status["ollama_version"] == "0.5.7"


def test_get_discovery_service_singleton():
    """Test that get_discovery_service returns the same instance."""
    import app.services.ollama_discovery_service as ods_module
    ods_module._discovery_service = None

    service1 = get_discovery_service()
    service2 = get_discovery_service()
    assert service1 is service2
