import React, { useState, useRef, useEffect } from 'react';
import { MapPin, Navigation, Search, X, Crosshair } from 'lucide-react';
import { Input } from '../design/forms';
import { Button } from '../design/primitives';
import { cx } from '../design/primitives';
import { intelService } from '../api/services/intel.service';
import type { PlaceResult } from '../api/services/intel.service';

export interface Location {
  name: string;
  lat: number;
  lon: number;
  source: 'search' | 'click' | 'gps' | 'default';
  radiusKm?: number;
}

interface LocationSelectorProps {
  onLocationChange: (location: Location | null) => void;
  currentLocation: Location | null;
  disabled?: boolean;
}

type SearchResult = PlaceResult;

/** Nilgiris ML model region (W, S, E, N). Outside it the model makes no prediction. */
export const MODEL_REGION = { west: 76.0, south: 11.0, east: 77.0, north: 12.0 };
export const inModelRegion = (lat: number, lon: number) =>
  lon >= MODEL_REGION.west && lon <= MODEL_REGION.east && lat >= MODEL_REGION.south && lat <= MODEL_REGION.north;

const DEFAULT_LOCATIONS: Location[] = [
  { name: 'Nilgiris Region', lat: 11.5, lon: 76.5, source: 'default', radiusKm: 100 },
  { name: 'Ooty (Udhagamandalam)', lat: 11.4102, lon: 76.6950, source: 'default', radiusKm: 25 },
  { name: 'Coonoor', lat: 11.3530, lon: 76.7959, source: 'default', radiusKm: 20 },
  { name: 'Kotagiri', lat: 11.4210, lon: 76.8610, source: 'default', radiusKm: 20 },
  { name: 'Salem', lat: 11.6643, lon: 78.1460, source: 'default', radiusKm: 50 },
  { name: 'Chennai', lat: 13.0827, lon: 80.2707, source: 'default', radiusKm: 50 },
];

const LocationSelector: React.FC<LocationSelectorProps> = ({ onLocationChange, currentLocation, disabled }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [gettingLocation, setGettingLocation] = useState(false);
  const [locationError, setLocationError] = useState<string | null>(null);
  const [radiusKm, setRadiusKm] = useState(currentLocation?.radiusKm ?? 50);
  const [searchNote, setSearchNote] = useState<string | null>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const searchSeq = useRef(0);

  // Close dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Server-side place search: coordinates, built-in gazetteer, then OpenStreetMap (keeps the browser CSP at 'self').
  const searchLocations = async (query: string) => {
    if (!query.trim() || query.trim().length < 2) {
      setSearchResults([]);
      return;
    }
    const seq = ++searchSeq.current;
    setSearching(true);
    setLocationError(null);
    setSearchNote(null);
    try {
      const r = await intelService.geoSearch(query.trim());
      if (seq !== searchSeq.current) return; // a newer search has started
      setSearchResults(r.data.results);
      if (r.data.external?.error) setSearchNote(`${r.data.external.error}. Showing built-in places only.`);
      else if (r.data.results.length === 0) setSearchNote('No matching place. Try a town name or coordinates such as 11.41, 76.70.');
    } catch {
      if (seq !== searchSeq.current) return;
      setLocationError('Place search is unavailable. Quick locations and map clicks still work.');
      setSearchResults([]);
    } finally {
      if (seq === searchSeq.current) setSearching(false);
    }
  };

  // Debounced search
  useEffect(() => {
    const timer = setTimeout(() => {
      if (searchQuery.trim().length >= 2) {
        searchLocations(searchQuery);
      } else {
        setSearchResults([]);
      }
    }, 300);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  // Get current browser location
  const getCurrentLocation = () => {
    if (!navigator.geolocation) {
      setLocationError('Geolocation not supported by this browser');
      return;
    }

    setGettingLocation(true);
    setLocationError(null);

    navigator.geolocation.getCurrentPosition(
      (position) => {
        const loc: Location = {
          name: 'Current Location',
          lat: position.coords.latitude,
          lon: position.coords.longitude,
          source: 'gps',
          radiusKm,
        };
        onLocationChange(loc);
        setIsOpen(false);
        setGettingLocation(false);
      },
      (error) => {
        setLocationError(`Location access ${error.message === 'Permission denied' ? 'denied' : 'failed'}`);
        setGettingLocation(false);
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 300000 }
    );
  };

  const selectLocation = (loc: Location) => {
    onLocationChange({ ...loc, radiusKm });
    setIsOpen(false);
    setSearchQuery('');
    setSearchResults([]);
  };

  const selectSearchResult = (result: SearchResult) => {
    const loc: Location = {
      name: result.name || result.display_name.split(',')[0].trim(),
      lat: Number(result.lat),
      lon: Number(result.lon),
      source: 'search',
      radiusKm,
    };
    selectLocation(loc);
  };

  const clearLocation = () => {
    onLocationChange(null);
    setIsOpen(false);
  };

  const formatCoords = (lat: number, lon: number) => `${Number(lat).toFixed(4)}, ${Number(lon).toFixed(4)}`;

  return (
    <div className="relative" ref={dropdownRef}>
      {/* Location display button and (separate) clear button: buttons must not be nested */}
      <div className={cx('flex items-center rounded-md border border-line transition-colors hover:bg-surface-3', disabled && 'opacity-60')}>
        <button
          type="button"
          onClick={() => !disabled && setIsOpen(!isOpen)}
          disabled={disabled}
          className={cx('flex min-w-0 flex-1 items-center gap-2 rounded-md px-3 py-2 text-left text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent',
            disabled && 'cursor-not-allowed')}
          aria-haspopup="dialog"
          aria-expanded={isOpen}
        >
          <MapPin size={16} className={cx(currentLocation ? 'text-accent' : 'text-fg-subtle')} aria-hidden />
          <span className="min-w-0 flex-1 truncate">{currentLocation ? currentLocation.name : 'Select location'}</span>
        </button>
        {currentLocation && (
          <button type="button" onClick={clearLocation} className="mr-1 rounded p-1 hover:bg-surface-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" aria-label="Clear location">
            <X size={14} aria-hidden />
          </button>
        )}
      </div>

      {/* Dropdown */}
      {isOpen && (
        <div className="absolute left-0 top-full z-[1100] mt-1 w-[360px] max-w-[calc(100vw-2rem)] rounded-lg border border-line bg-surface shadow-pop">
          <div className="p-3">
            {/* Current location button */}
            <button
              type="button"
              onClick={getCurrentLocation}
              disabled={gettingLocation}
              className="mb-3 flex w-full items-center gap-2 rounded-md border border-line px-3 py-2 text-left text-sm hover:bg-surface-3 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Navigation size={16} className={gettingLocation ? 'animate-spin' : ''} aria-hidden />
              <span>{gettingLocation ? 'Getting location...' : 'Use my current location'}</span>
            </button>

            {/* Search input */}
            <div className="relative mb-3">
              <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-subtle" aria-hidden />
              <Input
                type="text"
                placeholder="Search city, town, or coordinates..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="pl-9"
                autoFocus
              />
            </div>

            {/* Search results */}
            {searching && (
              <div className="py-2 text-center text-xs text-fg-subtle">Searching...</div>
            )}

            {searchNote && !searching && (
              <div className="mb-2 rounded-md bg-surface-2 px-3 py-2 text-xs text-fg-muted">{searchNote}</div>
            )}

            {locationError && (
              <div className="mb-2 rounded-md bg-critical/10 px-3 py-2 text-xs text-critical">{locationError}</div>
            )}

            {searchResults.length > 0 && (
              <ul className="mb-3 max-h-48 overflow-y-auto rounded-md border border-line">
                {searchResults.map((result, idx) => (
                  <li key={`${result.lat},${result.lon},${idx}`}>
                    <button
                      type="button"
                      onClick={() => selectSearchResult(result)}
                      className="flex w-full items-start gap-2 px-3 py-2 text-left text-sm hover:bg-surface-3"
                    >
                      <MapPin size={14} className="mt-0.5 shrink-0 text-fg-subtle" aria-hidden />
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium">{result.name || result.display_name.split(',')[0]}</div>
                        <div className="truncate text-xs text-fg-subtle">{result.display_name}</div>
                        <div className="text-xs text-fg-subtle">
                          {formatCoords(result.lat, result.lon)} · {result.source === 'openstreetmap' ? 'OpenStreetMap' : result.source === 'gazetteer' ? 'built-in' : 'coordinates'}
                          {!result.in_model_region && <span className="text-warning"> · outside ML model region</span>}
                        </div>
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {/* Default locations */}
            <div className="mb-3">
              <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-fg-subtle">Quick locations</div>
              <ul className="space-y-1">
                {DEFAULT_LOCATIONS.map((loc) => (
                  <li key={loc.name}>
                    <button
                      type="button"
                      onClick={() => selectLocation(loc)}
                      className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-surface-3"
                    >
                      <Crosshair size={14} className="text-fg-subtle" aria-hidden />
                      <span className="flex-1">{loc.name}</span>
                      <span className="text-xs text-fg-subtle">{formatCoords(loc.lat, loc.lon)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>

            {/* Radius selector */}
            <div className="pt-2 border-t border-line">
              <label className="mb-1 block text-xs font-semibold uppercase tracking-wider text-fg-subtle">
                Search radius: {radiusKm} km
              </label>
              <input
                type="range"
                min={10}
                max={200}
                step={10}
                value={radiusKm}
                onChange={(e) => setRadiusKm(Number(e.target.value))}
                className="w-full"
              />
              <div className="flex justify-between text-xs text-fg-subtle">
                <span>10 km</span>
                <span>200 km</span>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default LocationSelector;
