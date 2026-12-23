import apiClient from '../index';
import { MlForecast, ModelStatus, RiskOverview } from '../interfaces';

export const riskService = {
  async overview(): Promise<RiskOverview> {
    return (await apiClient.get('/risk/overview')).data;
  },
  async modelStatus(): Promise<ModelStatus> {
    return (await apiClient.get('/risk/model-status')).data;
  },
  async mlForecast(): Promise<MlForecast> {
    return (await apiClient.get('/risk/ml-forecast')).data;
  },
};
