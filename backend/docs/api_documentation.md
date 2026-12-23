# FIRELINE 360 API Documentation

## Overview
The FIRELINE 360 API provides a complete interface for monitoring and analyzing wildfire data through AI-powered algorithms. The API supports real-time detection of wildfires, environmental data integration, and intelligent risk prediction.

## Endpoints

### Health Check
- **GET** `/health`
- Returns health status of the API service

### Fire Detection Events
- **GET** `/fires` - Get all fire detection events
- **GET** `/fires/{id}` - Get a specific fire event by ID
- **POST** `/fires` - Create a new fire detection event

### Weather Data Integration
- **GET** `/weather` - Get all weather observations  
- **GET** `/weather/{id}` - Get a specific weather record by ID
- **POST** `/weather` - Create a new weather observation

### Risk Analysis
- **GET** `/risk/overview` - Get overall wildfire risk overview
- **POST** `/risk/predict` - Predict wildfire risk based on environmental factors

### Dashboard
- **GET** `/dashboard/summary` - Get dashboard summary data

### AI Assistant
- **POST** `/assistant/chat` - Interact with the AI assistant

### Reports
- **GET** `/reports/summary` - Get report summaries

## Data Models

### Fire Detection Event (FireEvent)
- `id`: Integer (Primary Key)
- `latitude`: Float (Latitude coordinate)
- `longitude`: Float (Longitude coordinate)
- `detection_time`: DateTime (Time of detection)
- `confidence`: Float (Detection confidence percentage)
- `satellite_source`: String (Satellite data source)
- `brightness_temperature`: Float (Temperature reading)
- `description`: Text (Description of detection)

### Weather Observation (WeatherObservation)
- `id`: Integer (Primary Key)
- `latitude`: Float (Latitude coordinate)
- `longitude`: Float (Longitude coordinate)
- `timestamp`: DateTime (Time of observation)
- `temperature`: Float (Temperature in Celsius)
- `humidity`: Float (Humidity percentage)
- `wind_speed`: Float (Wind speed in km/h)
- `precipitation`: Float (Precipitation in mm)
- `description`: Text (Description of weather conditions)

## Implementation Notes
- All API endpoints follow REST conventions
- Data validation and error handling is implemented
- Services integrate with data sources (NASA FIRMS, Open-Meteo)
- Sample fallback data is provided for development purposes