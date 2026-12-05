/**
 * Map inside the island (Leaflet + OpenStreetMap tiles darkened with CSS).
 * Shows the route (OSRM), markers (origin/destination/results) and a bar with
 * distance · time · "Open in Google Maps".
 */
import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { HugeiconsIcon } from '@hugeicons/react';
import { ArrowRight01Icon } from '@hugeicons/core-free-icons';
import { KokoApiService } from '../services/kokoApi';
import { Markdown } from './Markdown';

export interface MapPoint { lat: number; lon: number; name?: string; address?: string; kind?: 'origin' | 'dest' | 'result'; distance_m?: number }
export interface MapData {
  center: MapPoint;
  zoom: number;
  title?: string;
  markers: MapPoint[];
  route?: { geometry: { type: 'LineString'; coordinates: [number, number][] }; distance_m: number; duration_s: number; mode: string } | null;
  url?: string;
}

const pin = (kind: MapPoint['kind']) =>
  L.divIcon({ className: `kmap-pin kmap-pin-${kind ?? 'result'}`, iconSize: [14, 14], iconAnchor: [7, 7] });

export function MapView({ map, text, onClose }: { map: MapData; text?: string; onClose?: () => void }) {
  const el = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!el.current) return;
    const m = L.map(el.current, { zoomControl: false, attributionControl: true }).setView([map.center.lat, map.center.lon], map.zoom);
    // Standard OpenStreetMap tiles (no key); darkened with CSS (.kmap-tiles) to match the island.
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, className: 'kmap-tiles',
      attribution: '© OpenStreetMap',
    }).addTo(m);
    L.control.zoom({ position: 'bottomright' }).addTo(m);
    const bounds: L.LatLngExpression[] = [];
    if (map.route?.geometry) {
      const latlngs = map.route.geometry.coordinates.map(([lon, lat]) => [lat, lon] as [number, number]);
      // halo + line in the accent color
      L.polyline(latlngs, { color: '#000', weight: 8, opacity: 0.35 }).addTo(m);
      L.polyline(latlngs, { color: getComputedStyle(el.current).getPropertyValue('--island-accent') || '#5DCAA5', weight: 4.5 }).addTo(m);
      bounds.push(...latlngs);
    }
    for (const p of map.markers) {
      const mk = L.marker([p.lat, p.lon], { icon: pin(p.kind) }).addTo(m);
      if (p.name) mk.bindTooltip(p.name, { direction: 'top', offset: [0, -8], className: 'kmap-tip' });
      bounds.push([p.lat, p.lon]);
    }
    if (bounds.length > 1) m.fitBounds(L.latLngBounds(bounds), { padding: [28, 28], maxZoom: 16 });
    // the island grows with an animation: recalculate the size when it settles
    const t = window.setTimeout(() => m.invalidateSize(), 450);
    return () => { window.clearTimeout(t); m.remove(); };
  }, [map]);

  const r = map.route;
  const fmtD = (m: number) => (m >= 1000 ? `${(m / 1000).toFixed(1).replace('.', ',')} km` : `${Math.round(m)} m`);
  const fmtT = (s: number) => { const min = Math.max(1, Math.round(s / 60)); return min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`; };
  const modeTxt = r ? ({ car: 'en coche', foot: 'andando', bike: 'en bici' } as Record<string, string>)[r.mode] ?? '' : '';

  return (
    <div className="kmap">
      <div className="kmap-map" ref={el} />
      <div className="kmap-bar">
        <div className="kmap-info">
          {r ? (
            <><strong>{fmtT(r.duration_s)}</strong> {modeTxt} · {fmtD(r.distance_m)}<span className="kmap-sub">{map.title}</span></>
          ) : text ? <Markdown text={text.split('\n').slice(0, 1).join('')} /> : <strong>{map.title}</strong>}
        </div>
        {map.url && (
          <button className="ans-btn ans-btn-main" onClick={() => KokoApiService.openUrl(map.url!)}>
            Google Maps <HugeiconsIcon icon={ArrowRight01Icon} size={14} />
          </button>
        )}
        {onClose && <button className="ans-btn" onClick={onClose} aria-label="Cerrar mapa">✕</button>}
      </div>
    </div>
  );
}
