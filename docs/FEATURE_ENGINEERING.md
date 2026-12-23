# FIRELINE 360 - Feature Engineering Documentation

> **HISTORICAL / SUPERSEDED (2026-12-22).** This file records an earlier state of the project. Docker is no longer used, and APIs, ML and features have changed. Current status: `docs/DEVIN_CONTINUATION_STATUS.md` and `docs/FIRELINE_360_FINAL_VERIFICATION_REPORT.md`.

## Overview

This document describes the feature engineering pipeline for wildfire occurrence prediction in FIRELINE 360.

## Feature Categories

### 1. Weather Features

Weather features are the primary drivers of wildfire risk and are sourced from Open-Meteo API.

| Feature | Description | Data Type | Range | Source |
|---------|-------------|-----------|-------|--------|
| temperature | Air temperature at 2m above ground | float | -50 to 50 °C | Open-Meteo |
| humidity | Relative humidity at 2m above ground | float | 0 to 100 % | Open-Meteo |
| wind_speed | Wind speed at 10m above ground | float | 0 to 200 km/h | Open-Meteo |
| wind_direction | Wind direction at 10m above ground | float | 0 to 360 degrees | Open-Meteo |
| precipitation | Total precipitation | float | 0 to 500 mm | Open-Meteo |

### 2. Temporal Features

Temporal features capture seasonal and time-based patterns in wildfire occurrence.

| Feature | Description | Data Type | Range | Source |
|---------|-------------|-----------|-------|--------|
| month | Month of year | int | 1 to 12 | Derived from timestamp |
| day_of_year | Day of year (1-366) | int | 1 to 366 | Derived from timestamp |
| season | Season category | string | winter, spring, summer, fall | Derived from month |
| is_weekend | Whether day is weekend | bool | true/false | Derived from timestamp |
| hour_of_day | Hour of day (0-23) | int | 0 to 23 | Derived from timestamp |

### 3. Geographic Features

Geographic features capture spatial variation in wildfire risk.

| Feature | Description | Data Type | Range | Source |
|---------|-------------|-----------|-------|--------|
| latitude | Latitude coordinate | float | -90 to 90 | Input |
| longitude | Longitude coordinate | float | -180 to 180 | Input |
| elevation | Elevation above sea level | float | 0 to 8848 m | External dataset |
| slope | Terrain slope | float | 0 to 90 degrees | Derived from elevation |
| aspect | Terrain aspect | float | 0 to 360 degrees | Derived from elevation |
| distance_to_water | Distance to nearest water body | float | 0 to 1000 km | External dataset |
| land_cover_type | Land cover classification | string | forest, grassland, urban, etc. | External dataset |

### 4. Historical Features

Historical features capture past fire activity in an area.

| Feature | Description | Data Type | Range | Source |
|---------|-------------|-----------|-------|--------|
| days_since_last_fire | Days since last fire in area | int | 0 to 3650 | Historical FIRMS data |
| historical_fire_density | Number of fires per km² in past year | float | 0 to 100 | Historical FIRMS data |
| fire_recurrence_count | Number of fires in area in past 5 years | int | 0 to 50 | Historical FIRMS data |
| avg_fire_size | Average fire size in area | float | 0 to 10000 ha | Historical FIRMS data |

### 5. Derived Features

Derived features combine base features to create more informative predictors.

| Feature | Description | Formula | Range |
|---------|-------------|---------|-------|
| heat_index | Perceived temperature considering humidity | Complex formula | -30 to 60 °C |
| wind_chill | Perceived temperature considering wind | Complex formula | -50 to 30 °C |
| dew_point | Temperature at which air becomes saturated | Complex formula | -50 to 40 °C |
| vapor_pressure_deficit | Atmospheric moisture demand | Complex formula | 0 to 10 kPa |
| fire_weather_index | Standard fire danger index | Complex formula | 0 to 100 |

## Feature Extraction Implementation

### Weather Features

```python
def extract_weather_features(weather_data: dict) -> dict:
    """Extract weather features from Open-Meteo response."""
    return {
        'temperature': weather_data.get('temperature', 0),
        'humidity': weather_data.get('humidity', 50),
        'wind_speed': weather_data.get('wind_speed', 0),
        'wind_direction': weather_data.get('wind_direction', 0),
        'precipitation': weather_data.get('precipitation', 0)
    }
```

### Temporal Features

```python
from datetime import datetime
import math

def extract_temporal_features(timestamp: datetime) -> dict:
    """Extract temporal features from timestamp."""
    return {
        'month': timestamp.month,
        'day_of_year': timestamp.timetuple().tm_yday,
        'season': get_season(timestamp.month),
        'is_weekend': timestamp.weekday() >= 5,
        'hour_of_day': timestamp.hour
    }

def get_season(month: int) -> str:
    """Get season from month."""
    if month in [12, 1, 2]:
        return 'winter'
    elif month in [3, 4, 5]:
        return 'spring'
    elif month in [6, 7, 8]:
        return 'summer'
    else:
        return 'fall'
```

### Geographic Features

```python
def extract_geographic_features(latitude: float, longitude: float) -> dict:
    """Extract geographic features."""
    return {
        'latitude': latitude,
        'longitude': longitude,
        # Elevation would come from external dataset
        'elevation': get_elevation(latitude, longitude)
    }

def get_elevation(latitude: float, longitude: float) -> float:
    """Get elevation from external dataset (placeholder)."""
    # In production, this would query an elevation API or dataset
    # For Nilgiris, average elevation is ~1850m
    return 1850.0
```

### Historical Features

```python
def extract_historical_features(
    latitude: float,
    longitude: float,
    historical_fires: list
) -> dict:
    """Extract historical fire features."""
    # Filter fires within radius
    nearby_fires = filter_fires_by_radius(
        historical_fires, latitude, longitude, radius_km=10
    )
    
    if not nearby_fires:
        return {
            'days_since_last_fire': 3650,  # 10 years
            'historical_fire_density': 0,
            'fire_recurrence_count': 0,
            'avg_fire_size': 0
        }
    
    # Calculate features
    last_fire = max(nearby_fires, key=lambda x: x['timestamp'])
    days_since_last = (datetime.utcnow() - last_fire['timestamp']).days
    
    one_year_ago = datetime.utcnow() - timedelta(days=365)
    recent_fires = [f for f in nearby_fires if f['timestamp'] > one_year_ago]
    
    area_km2 = math.pi * 10**2  # Area of 10km radius circle
    fire_density = len(recent_fires) / area_km2
    
    five_years_ago = datetime.utcnow() - timedelta(days=365*5)
    old_fires = [f for f in nearby_fires if f['timestamp'] > five_years_ago]
    
    avg_size = sum(f.get('size_ha', 0) for f in nearby_fires) / len(nearby_fires)
    
    return {
        'days_since_last_fire': days_since_last,
        'historical_fire_density': fire_density,
        'fire_recurrence_count': len(old_fires),
        'avg_fire_size': avg_size
    }
```

### Derived Features

```python
def calculate_heat_index(temperature: float, humidity: float) -> float:
    """Calculate heat index (Rothfusz regression)."""
    if temperature < 27 or humidity < 40:
        return temperature
    
    T = temperature
    RH = humidity
    
    # Simplified heat index formula
    HI = (-42.379 + 2.04901523*T + 10.14333127*RH - 0.22475541*T*RH
          - 0.00683783*T*T - 0.05481717*RH*RH + 0.00122874*T*T*RH
          + 0.00085282*T*RH*RH - 0.00000199*T*T*RH*RH)
    
    return HI

def calculate_wind_chill(temperature: float, wind_speed: float) -> float:
    """Calculate wind chill (North American formula)."""
    if temperature > 10 or wind_speed < 4.8:
        return temperature
    
    WC = 13.12 + 0.6215*temperature - 11.37*(wind_speed**0.16) + 0.3965*temperature*(wind_speed**0.16)
    return WC

def calculate_vapor_pressure_deficit(temperature: float, humidity: float) -> float:
    """Calculate vapor pressure deficit."""
    # Saturation vapor pressure
    es = 6.112 * math.exp((17.67 * temperature) / (temperature + 243.5))
    # Actual vapor pressure
    ea = es * (humidity / 100)
    # Vapor pressure deficit
    vpd = es - ea
    return vpd
```

## Feature Normalization

### Min-Max Scaling

```python
def normalize_min_max(value: float, min_val: float, max_val: float) -> float:
    """Normalize value to 0-1 range using min-max scaling."""
    return (value - min_val) / (max_val - min_val)
```

### Z-Score Standardization

```python
def normalize_zscore(value: float, mean: float, std: float) -> float:
    """Normalize value using z-score standardization."""
    return (value - mean) / std
```

## Feature Selection

### Correlation Analysis

```python
import pandas as pd

def analyze_feature_correlation(features_df: pd.DataFrame):
    """Analyze correlation between features."""
    correlation_matrix = features_df.corr()
    return correlation_matrix
```

### Feature Importance

```python
from sklearn.ensemble import RandomForestClassifier

def get_feature_importance(X, y):
    """Get feature importance using Random Forest."""
    rf = RandomForestClassifier(n_estimators=100, random_state=42)
    rf.fit(X, y)
    
    importance_dict = dict(zip(X.columns, rf.feature_importances_))
    return sorted(importance_dict.items(), key=lambda x: x[1], reverse=True)
```

## Temporal Feature Construction

### Preventing Target Leakage

**CRITICAL**: When constructing temporal features, ensure that:

1. **No Future Information**: Features must only use data available at prediction time
2. **Temporal Alignment**: Weather data must precede the fire occurrence
3. **Lookback Windows**: Historical features use data before the prediction point

**Example of CORRECT feature construction:**

```python
# For predicting fire on day T
features_day_T = {
    'temperature': weather_data[T],        # Weather at time T
    'humidity': weather_data[T],
    'precipitation_sum': sum(weather_data[T-7:T]),  # Past 7 days
    'days_since_last_fire': (T - last_fire_date).days  # Historical
}
```

**Example of INCORRECT feature construction (target leakage):**

```python
# DO NOT DO THIS - uses future information
features_day_T = {
    'temperature': weather_data[T],        # OK
    'precipitation_sum': sum(weather_data[T:T+7]),  # WRONG - uses future
    'next_day_fire': fire_data[T+1]         # WRONG - uses future label
}
```

## Geographic Feature Construction

### Preventing Spatial Leakage

**CRITICAL**: When constructing geographic features:

1. **Geographic Holdout**: Train on some regions, test on others
2. **Buffer Zones**: Exclude data near training region boundaries
3. **Spatial Autocorrelation**: Account for spatial dependence

**Example of CORRECT geographic split:**

```python
# Split by geographic region
regions = df['region'].unique()
train_regions = regions[:4]  # Train on 4 regions
test_regions = regions[4:]   # Test on remaining regions

train_data = df[df['region'].isin(train_regions)]
test_data = df[df['region'].isin(test_regions)]
```

## Missing Value Handling

### Strategies

1. **Drop**: Remove samples with missing values (if few)
2. **Impute**: Fill with mean/median/mode
3. **Indicator**: Add missing indicator flag
4. **Model-based**: Use model to predict missing values

```python
def handle_missing_values(features_df: pd.DataFrame):
    """Handle missing values in features."""
    # Numerical: impute with median
    numerical_cols = features_df.select_dtypes(include=['number']).columns
    for col in numerical_cols:
        features_df[col].fillna(features_df[col].median(), inplace=True)
    
    # Categorical: impute with mode
    categorical_cols = features_df.select_dtypes(include=['object']).columns
    for col in categorical_cols:
        features_df[col].fillna(features_df[col].mode()[0], inplace=True)
    
    return features_df
```

## Feature Schema Persistence

### Save Feature Schema

```python
import json

def save_feature_schema(features: dict, schema_path: str):
    """Save feature schema for validation during inference."""
    schema = {
        'feature_names': list(features.keys()),
        'feature_types': {k: type(v).__name__ for k, v in features.items()},
        'feature_ranges': {k: [0, 100] for k in features.keys()}  # Example ranges
    }
    
    with open(schema_path, 'w') as f:
        json.dump(schema, f, indent=2)
```

### Load and Validate Feature Schema

```python
def validate_features(features: dict, schema_path: str) -> tuple:
    """Validate features against schema."""
    with open(schema_path, 'r') as f:
        schema = json.load(f)
    
    expected_features = set(schema['feature_names'])
    actual_features = set(features.keys())
    
    missing = expected_features - actual_features
    extra = actual_features - expected_features
    
    if missing or extra:
        return False, f"Missing: {missing}, Extra: {extra}"
    
    return True, "Schema valid"
```

## References

- Open-Meteo API Documentation: https://open-meteo.com/en/docs
- Fire Weather Indices: Canadian Fire Weather Index System
- Feature Engineering Best Practices: "Feature Engineering for Machine Learning"
