from typing import List, Dict, Any, Tuple
import math
import logging
from shapely.geometry import Point

logger = logging.getLogger(__name__)

class GeoSpatialService:
    """
    Service for handling geospatial operations and geographic data foundations.
    """

    def __init__(self):
        pass
    
    @staticmethod
    def calculate_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """
        Calculate the great circle distance between two points on earth using haversine formula.
        
        Args:
            lat1 (float): Latitude of first point
            lon1 (float): Longitude of first point
            lat2 (float): Latitude of second point
            lon2 (float): Longitude of second point
            
        Returns:
            Distance in kilometers
        """
        try:
            # Convert degrees to radians
            lat1_rad = math.radians(lat1)
            lon1_rad = math.radians(lon1)
            lat2_rad = math.radians(lat2)
            lon2_rad = math.radians(lon2)
            
            # Haversine formula
            dlat = lat2_rad - lat1_rad
            dlon = lon2_rad - lon1_rad
            
            a = math.sin(dlat/2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon/2)**2
            c = 2 * math.asin(math.sqrt(a))
            
            # Radius of earth in kilometers
            r = 6371
            
            return c * r
            
        except Exception as e:
            logger.error(f"Error calculating distance: {e}")
            raise
    
    @staticmethod
    def calculate_centroid(points: List[Tuple[float, float]]) -> Tuple[float, float]:
        """
        Calculate the centroid of multiple geographic points.
        
        Args:
            points (List[Tuple[float, float]]): List of (latitude, longitude) tuples
            
        Returns:
            Tuple of (centroid_latitude, centroid_longitude)
        """
        try:
            if not points:
                raise ValueError("Points list cannot be empty")
            
            # Calculate centroid by averaging coordinates
            latitudes = [lat for lat, lon in points]
            longitudes = [lon for lat, lon in points]
            
            avg_lat = sum(latitudes) / len(latitudes)
            avg_lon = sum(longitudes) / len(longitudes)
            
            return (avg_lat, avg_lon)
            
        except Exception as e:
            logger.error(f"Error calculating centroid: {e}")
            raise
    
    @staticmethod
    def calculate_bounding_box(points: List[Tuple[float, float]]) -> Dict[str, float]:
        """
        Calculate bounding box for a set of geographic points.
        
        Args:
            points (List[Tuple[float, float]]): List of (latitude, longitude) tuples
            
        Returns:
            Dictionary with min/max coordinates
        """
        try:
            if not points:
                raise ValueError("Points list cannot be empty")
            
            lats = [lat for lat, lon in points]
            lons = [lon for lat, lon in points]
            
            return {
                'min_latitude': min(lats),
                'max_latitude': max(lats),
                'min_longitude': min(lons),
                'max_longitude': max(lons)
            }
            
        except Exception as e:
            logger.error(f"Error calculating bounding box: {e}")
            raise
    
    @staticmethod
    def within_radius(lat1: float, lon1: float, lat2: float, lon2: float, radius_km: float) -> bool:
        """
        Check if two geographic points are within a specified radius.
        
        Args:
            lat1 (float): Latitude of first point
            lon1 (float): Longitude of first point
            lat2 (float): Latitude of second point
            lon2 (float): Longitude of second point
            radius_km (float): Radius in kilometers
            
        Returns:
            Boolean indicating if points are within radius
        """
        try:
            distance = GeoSpatialService.calculate_distance(lat1, lon1, lat2, lon2)
            return distance <= radius_km
            
        except Exception as e:
            logger.error(f"Error checking radius: {e}")
            raise
    
    def get_geographic_context(self, latitude: float, longitude: float) -> Dict[str, Any]:
        """
        Get geographic context information for a given location.
        
        Args:
            latitude (float): Latitude of the location
            longitude (float): Longitude of the location
            
        Returns:
            Geographic context information
        """
        try:
            # Placeholder for getting geographic context (e.g., country, region, etc.)
            return {
                "coordinates": (latitude, longitude),
                "timezone": "UTC",  # placeholder
                "elevation": 0.0,   # placeholder
                "local_time": "2026-12-19T14:00:00Z"  # placeholder
            }
            
        except Exception as e:
            logger.error(f"Error getting geographic context: {e}")
            raise