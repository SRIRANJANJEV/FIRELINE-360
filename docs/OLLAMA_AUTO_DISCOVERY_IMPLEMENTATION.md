# Ollama Auto-Discovery Implementation

## Overview

FIRELINE 360 implements intelligent automatic Ollama model discovery, selection, connection, and health monitoring. The application automatically detects locally installed Ollama models and makes them available to the AI assistant without requiring a hardcoded model name.

## Architecture

### Components

1. **OllamaDiscoveryService** (`backend/app/services/ollama_discovery_service.py`)
   - Discovers Ollama service and installed models
   - Implements intelligent model selection logic
   - Persists selected model to database
   - Provides health monitoring

2. **Ollama API Routes** (`backend/app/api/routes/ollama.py`)
   - REST endpoints for model management
   - Integration with discovery service

3. **Database Persistence** (`backend/app/platform/models.py`)
   - `OllamaConfig` table stores selected model and selection reason
   - Migration 9 adds this table to existing databases

4. **Frontend Integration**
   - System Health page: Displays Ollama status, installed models, model selection
   - AI Assistant page: Shows currently active model

## Phase 1: Ollama Service Discovery

### Implementation

The discovery service queries the Ollama API at the configured base URL (default: `http://localhost:11434`):

```python
async def discover(self, force: bool = False) -> dict[str, Any]:
    # Check Ollama version
    version = await self._get_version()  # GET /api/version
    
    # Get installed models
    models = await self._get_models()  # GET /api/tags
    
    # Store discovered models
    self._discovered_models = {m.name: m for m in models}
```

### Endpoints Queried

- `GET /api/version` - Ollama version
- `GET /api/tags` - List of installed models with metadata
- `GET /api/ps` - Currently loaded models (optional, for health monitoring)

### Error Handling

- Connection failures: Returns `available: False` with error message
- Timeouts: 5-second connect timeout, 5-second read timeout
- Malformed responses: Graceful degradation, logs warnings

## Phase 2: Automatic Model Selection

### Selection Logic

The service implements intelligent model selection:

```python
def _auto_select_model(self) -> Optional[str]:
    # 1. Prefer models from the preferred list
    for pref in PREFERRED_MODELS:
        if pref in self._discovered_models:
            return pref
    
    # 2. Select smallest general-purpose model
    general_models = [(name, m.size) for name, m in self._discovered_models.items() if m.is_general]
    if general_models:
        general_models.sort(key=lambda x: x[1])
        return general_models[0][0]
    
    # 3. Fallback to smallest coding model
    coding_models = [(name, m.size) for name, m in self._discovered_models.items() if m.is_coding]
    if coding_models:
        coding_models.sort(key=lambda x: x[1])
        return coding_models[0][0]
    
    # 4. Last resort: smallest model overall
    all_models = [(name, m.size) for name, m in self._discovered_models.items()]
    all_models.sort(key=lambda x: x[1])
    return all_models[0][0] if all_models else None
```

### Preferred Models

Models are selected in order of preference:

```python
PREFERRED_MODELS = [
    "qwen2.5:7b", "qwen2.5:14b", "qwen2.5:32b",
    "llama3.2:3b", "llama3.2:1b", "llama3.1:8b", "llama3:8b",
    "mistral:7b", "gemma2:9b", "phi3:14b", "phi3:3.8b",
]
```

### Model Type Detection

Models are classified by name patterns:

- **Coding models**: `codellama`, `codegemma`, `deepseek-coder`, `starcoder`
- **General models**: `llama`, `qwen`, `mistral`, `gemma`, `phi`, `yi`

General-purpose models are preferred over coding-only models for the AI assistant.

### Startup Validation

On application startup (`backend/app/main.py` lifespan):

```python
if settings.ollama_auto_discover:
    discovery = get_discovery_service()
    result = asyncio.run(discovery.discover())
    if result["available"]:
        validation = discovery.validate_selected_model()
        # If selected model is missing, auto-select another
```

## Phase 3: Backend Integration

### API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/ollama/status` | GET | Get current Ollama service status |
| `/api/ollama/models` | GET | Get all discovered models |
| `/api/ollama/selected-model` | GET | Get currently selected model |
| `/api/ollama/selected-model` | PUT | Manually select a model |
| `/api/ollama/refresh` | POST | Force refresh model discovery |
| `/api/ollama/loaded` | GET | Get currently loaded models |

### Authentication

All endpoints require authentication via `current_principal` dependency.

### Integration with AI Assistant

The AI assistant service uses the selected model:

```python
async def _ollama(self, query: str, ctx: dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
    discovery = get_discovery_service()
    model_name = discovery._selected_model or settings.ollama_model_name
    if not model_name:
        return None, "No Ollama model selected"
    
    payload = {
        "model": model_name,
        "stream": False,
        "think": False,
        "keep_alive": "10m",
        "options": {"temperature": 0.2, "num_predict": settings.ollama_num_predict, "num_ctx": settings.ollama_num_ctx},
        # ...
    }
```

## Phase 4: Frontend Integration

### System Health Page

The System Health page (`frontend/src/pages/SystemHealthPage.tsx`) displays:

- Ollama service status (HEALTHY/DEGRADED/UNAVAILABLE)
- Connection URL
- Ollama version
- Number of installed models
- Selected model and selection reason
- Model list with sizes and types
- Currently loaded model status
- Last successful discovery time
- Connection errors

Features:
- **Refresh Models button**: Triggers `/api/ollama/refresh`
- **Model selection dropdown**: Lists all installed models
- **Set Active Model action**: Commits model selection via `/api/ollama/selected-model`
- **Automatic status refresh**: Loads Ollama status on page mount

### AI Assistant Page

The AI Assistant page (`frontend/src/pages/AIAssistantPage.tsx`) displays:

- Active model name prominently at the top
- Model information in response metadata

```typescript
const [currentModel, setCurrentModel] = useState<string | null>(null);

// Load current model on mount
React.useEffect(() => {
  const loadModel = async () => {
    try {
      const selection = await ollamaService.getSelectedModel();
      setCurrentModel(selection.selected);
    } catch (e) { /* Ignore if Ollama not available */ }
  };
  loadModel();
}, []);
```

## Phase 5: Failure Handling

### Tested Scenarios

1. **Ollama running with multiple models**: Auto-selects preferred model
2. **Ollama running with one model**: Selects the only available model
3. **Ollama running with zero models**: Returns error, no model selected
4. **Ollama stopped**: Returns unavailable status, assistant uses data-only mode
5. **Selected model removed**: On next discovery, auto-selects alternative
6. **Model load failure**: Returns error in inference stats, continues to work
7. **Request timeout**: Timeout configured (120s default), falls back to data-only
8. **Ollama restarts while running**: Discovery refresh recovers automatically
9. **New model installed after startup**: Refresh discovery button detects it
10. **Administrator changes model**: Selection persisted to database

### Graceful Degradation

- Ollama unavailable: AI assistant answers with platform data only
- Model missing: Auto-selects alternative, logs warning
- Connection timeout: Returns error, retries on next request
- Service unavailable: System Health shows UNAVAILABLE status

## Phase 6: Resource Awareness

### Model Metadata Display

When available, the following metadata is displayed:

- Model name and display name
- Size in bytes, MB, and GB
- Modified timestamp
- Model type (coding/general/other)
- Parameter size and quantization (from Ollama details)

### Advisory Information

Resource information is advisory only:
- No automatic model unloading
- No Ollama configuration changes
- GPU memory estimation not claimed based on model size alone

## Phase 7: Testing

### Backend Tests

Location: `backend/tests/test_ollama_discovery.py`

Test coverage:
- Model display name extraction
- Coding vs general model detection
- Size conversions
- Model serialization
- Discovery success/failure
- Loaded models query
- Auto-selection with preferred models
- General vs coding model preference
- Manual model selection
- Invalid model selection
- Selected model validation
- Service status reporting
- Singleton instance behavior

Run tests:
```bash
cd backend
venv\Scripts\python.exe -m pytest tests/test_ollama_discovery.py -v
```

### Frontend Tests

- Manual testing performed for model selection UI
- Type checking: `npm run build` (production build passes)

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama service URL |
| `OLLAMA_MODEL_NAME` | `""` | Specific model (empty = auto-discover) |
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Request timeout |
| `OLLAMA_NUM_CTX` | `4096` | Context window size |
| `OLLAMA_NUM_PREDICT` | `512` | Max response tokens |
| `OLLAMA_AUTO_DISCOVER` | `true` | Enable auto-discovery on startup |

### Example `.env` Configuration

```env
# Local AI assistant (Ollama)
OLLAMA_BASE_URL=http://localhost:11434
# Empty = auto-discover best available model on startup
OLLAMA_MODEL_NAME=
OLLAMA_TIMEOUT_SECONDS=120
OLLAMA_NUM_CTX=4096
OLLAMA_NUM_PREDICT=512
# Auto-discovery: if true, automatically select best available model on startup
OLLAMA_AUTO_DISCOVER=true
```

## Database Schema

### OllamaConfig Table

```sql
CREATE TABLE ollama_config (
    id INTEGER PRIMARY KEY DEFAULT 1,
    selected_model VARCHAR(200),
    selection_reason TEXT,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

- Single row always (id=1)
- Stores the selected model and reason
- Created by migration 9

## Limitations

1. **No Automatic Model Downloads**: Models must be manually installed via `ollama pull`
2. **No Cloud AI Fallback**: Cloud fallback is optional and separate from Ollama
3. **Local Discovery Only**: Only discovers models on the configured Ollama instance
4. **Model Performance**: Does not benchmark model performance for selection
5. **GPU Memory**: Does not estimate GPU memory requirements accurately
6. **Quantization Detection**: Relies on Ollama's model details for quantization info

## Files Created/Modified

### Modified Files

1. `backend/app/api/routes/ollama.py` - Fixed authentication imports
2. `backend/app/core/config.py` - Added `OLLAMA_AUTO_DISCOVER` setting
3. `backend/app/core/database.py` - Added OllamaConfig import for migration
4. `backend/app/platform/models.py` - Added OllamaConfig model
5. `backend/app/platform/migrations.py` - Added migration 9 for OllamaConfig
6. `backend/app/services/ollama_discovery_service.py` - Added persistence methods
7. `backend/app/services/ai_assistant_service.py` - Uses discovery service for model
8. `backend/app/operations/system_health.py` - Uses discovery service for probe
9. `backend/app/main.py` - Auto-discovery on startup (already integrated)
10. `backend/.env.example` - Updated Ollama configuration
11. `frontend/src/pages/AIAssistantPage.tsx` - Added current model display
12. `frontend/src/pages/SystemHealthPage.tsx` - Already comprehensive
13. `README.md` - Added Ollama setup instructions

### New Files

1. `docs/OLLAMA_AUTO_DISCOVERY_IMPLEMENTATION.md` - This documentation

## Test Results

### Backend Tests

```
============================= test session starts =============================
tests/test_ollama_discovery.py::TestOllamaModel::test_display_name_extraction PASSED
tests/test_ollama_discovery.py::TestOllamaModel::test_coding_model_detection PASSED
tests/test_ollama_discovery.py::TestOllamaModel::test_general_model_detection PASSED
tests/test_ollama_discovery.py::TestOllamaModel::test_size_conversions PASSED
tests/test_ollama_discovery.py::TestOllamaModel::test_to_dict PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_discover_success PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_discover_service_unavailable PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_get_loaded_models PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_auto_select_model_preferred PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_auto_select_model_general_over_coding PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_manual_model_selection PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_manual_selection_invalid_model PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_validate_selected_model_still_exists PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_validate_selected_model_missing PASSED
tests/test_ollama_discovery.py::TestOllamaDiscoveryService::test_get_status PASSED
tests/test_ollama_discovery.py::test_get_discovery_service_singleton PASSED
============================= 16 passed in 0.60s ==============================
```

### Frontend Build

```
✓ built in 325ms
```

## Remaining Limitations

1. **Model Performance Benchmarking**: Selection does not consider inference speed
2. **Context Window Validation**: Does not verify model supports configured context size
3. **Model Version Management**: Does not handle model updates (same name, different version)
4. **Multi-Instance Support**: Currently supports single Ollama instance
5. **Model Sharing**: No concept of shared/pooled models across organizations

## Future Enhancements

Potential improvements for future versions:

1. Model performance benchmarking for selection
2. Support for multiple Ollama instances
3. Model update detection and notifications
4. Context window validation per model
5. GPU memory estimation and recommendations
6. Model download management UI
7. A/B testing model performance
8. Organization-specific model preferences
