# FIRELINE-360 Dashboard API Documentation

> **HISTORICAL / SUPERSEDED (2026-12-22).** This file records an earlier state of the project. Docker is no longer used, and APIs, ML and features have changed. Current status: `docs/DEVIN_CONTINUATION_STATUS.md` and `docs/FIRELINE_360_FINAL_VERIFICATION_REPORT.md`.

## Overview
The FIRELINE-360 Dashboard API provides comprehensive data access for monitoring and analyzing fire detection events, weather conditions, and risk assessments. The API endpoints expose key metrics and insights to support real-time decision-making.

## Endpoints

### `/dashboard/summary` - GET
Returns a comprehensive overview of the current state of the system.

**Response Schema:**
```json
{
  "total_recorded_fires": integer,
  "recent_fires": [array],
  "current_weather": {
    "temperature": float,
    "humidity": float,
    "wind_speed": float,
    "precipitation": float,
    "timestamp": datetime
  },
  "latest_risk_assessment": {
    "heuristic": integer,
    "ml": object,
    "timestamp": datetime
  },
  "data_source_availability": {
    "fires": boolean,
    "weather": boolean,
    "risk": boolean
  },
  "last_update_timestamps": {
    "fires": datetime,
    "weather": datetime,
    "risk": datetime
  }
}
```

### `/dashboard/fire_statistics` - GET
Provides detailed statistics and trends of fire detection events.

**Response Schema:**
```json
{
  "fires_by_date": {
    "date": integer
  },
  "geographic_distribution": {
    "total_fires": integer,
    "coordinates": [array]
  },
  "satellite_distribution": {
    "instrument": integer
  },
  "historical_trends": {
    "trend_data": [array],
    "total_fires": integer,
    "avg_confidence": float
  }
}
```

### `/dashboard/weather` - GET
Returns current weather conditions and summary data.

**Response Schema:**
```json
{
  "temperature": float,
  "humidity": float,
  "rainfall": float,
  "wind_speed": float,
  "wind_direction": string,
  "timestamp": datetime
}
```

### `/dashboard/risk_distribution` - GET
Provides risk categorization and geographic distribution of fire risks.

**Response Schema:**
```json
{
  "low_count": integer,
  "moderate_count": integer,
  "high_count": integer,
  "critical_count": integer,
  "geographic_risk_data": {
    "total_fires": integer,
    "coordinates": [array]
  },
  "risk_assessment_timestamps": {
    "heuristic": datetime,
    "ml": datetime
  },
  "heuristic_results": {
    "risk_levels": {
      "low": integer,
      "moderate": integer,
      "high": integer,
      "critical": integer
    },
    "timestamp": datetime
  },
  "ml_results": {
    "risk_levels": {
      "low": integer,
      "moderate": integer,
      "high": integer,
      "critical": integer
    },
    "timestamp": datetime
  }
}
```

### `/dashboard/recent_activity` - GET
Returns recent records across all data types to provide a complete view of system activity.

**Response Schema:**
```json
{
  "recent_fires": [array],
  "recent_weather_updates": [array],
  "recent_risk_assessments": [array]
}
```

## Usage Notes
- All endpoints return data for the most recent records available.
- The API supports real-time monitoring of fire detection events and environmental conditions.
- Risk assessments integrate both rule-based heuristics and ML model predictions.

## Authentication
API access requires authentication with a valid token provided via the `Authorization` header.

## Error Handling
All API endpoints follow consistent error handling:
- 401 Unauthorized for missing or invalid tokens
- 500 Internal Server Error for unexpected errors