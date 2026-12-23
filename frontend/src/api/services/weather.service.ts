import apiClient from '../index';
import { CurrentWeather, ForecastResponse, WeatherRecord } from '../interfaces';

export const weatherService = {
  async current(latitude?: number, longitude?: number): Promise<CurrentWeather> {
    return (await apiClient.get('/weather/current', { params: { latitude, longitude } })).data;
  },
  async forecast(hours = 24, latitude?: number, longitude?: number): Promise<ForecastResponse> {
    return (await apiClient.get('/weather/forecast', { params: { hours, latitude, longitude } })).data;
  },
  async history(limit = 200): Promise<WeatherRecord[]> {
    return (await apiClient.get('/weather', { params: { limit } })).data;
  },
};
