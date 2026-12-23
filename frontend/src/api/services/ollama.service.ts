import apiClient from '../index';

export interface OllamaModel {
  name: string;
  display_name: string;
  size_bytes: number;
  size_mb: number;
  size_gb: number;
  modified_at: string;
  is_coding: boolean;
  is_general: boolean;
  details: Record<string, unknown>;
}

export interface OllamaStatus {
  available: boolean;
  model_count: number;
  discovered_at: string | null;
  selected_model: string | null;
  selection_reason: string | null;
  ollama_version: string | null;
  base_url: string;
  last_error: string | null;
}

export interface OllamaDiscovery {
  available: boolean;
  version: string | null;
  base_url: string;
  models: OllamaModel[];
  model_count: number;
  discovered_at: string | null;
  duration_ms: number;
  error: string | null;
}

export interface OllamaSelection {
  selected: string | null;
  reason: string | null;
  model: OllamaModel | null;
  available_models: string[];
}

export interface OllamaLoaded {
  loaded: Array<{ name: string | null; size: number; vram: number }>;
  error: string | null;
}

export const ollamaService = {
  async getStatus(): Promise<OllamaStatus> {
    return (await apiClient.get('/ollama/status')).data;
  },
  async getModels(): Promise<{ models: OllamaModel[]; count: number; discovered_at: string | null }> {
    return (await apiClient.get('/ollama/models')).data;
  },
  async getSelectedModel(): Promise<OllamaSelection> {
    return (await apiClient.get('/ollama/selected-model')).data;
  },
  async setSelectedModel(modelName: string): Promise<OllamaSelection> {
    return (await apiClient.put('/ollama/selected-model', { model_name })).data;
  },
  async refreshDiscovery(): Promise<OllamaDiscovery> {
    return (await apiClient.post('/ollama/refresh')).data;
  },
  async getLoadedModels(): Promise<OllamaLoaded> {
    return (await apiClient.get('/ollama/loaded')).data;
  },
};
