import apiClient from '../index';
import { FireDetection, FireStats, IngestionSummary, LiveFiresResponse } from '../interfaces';

export const fireService = {
  async list(params: { days?: number; source?: string; confidence_level?: string; limit?: number } = {}): Promise<FireDetection[]> {
    return (await apiClient.get('/fires', { params })).data;
  },
  async live(dayRange = 1): Promise<LiveFiresResponse> {
    return (await apiClient.get('/fires/live', { params: { day_range: dayRange } })).data;
  },
  async ingest(dayRange = 1): Promise<IngestionSummary> {
    return (await apiClient.post('/fires/ingest', null, { params: { day_range: dayRange } })).data;
  },
  async stats(days = 30): Promise<FireStats> {
    return (await apiClient.get('/fires/stats', { params: { days } })).data;
  },
};
