import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef } from "react";
import { SceneSummary, tileUrl } from "../lib/api";

type Props = {
  scene?: SceneSummary;
  layer: string;
  onPick: (lon: number, lat: number) => void;
  marker?: [number, number];
};

export function MapView({ scene, layer, onPick, marker }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map>();
  const pin = useRef<maplibregl.Marker>();
  const pickRef = useRef(onPick);
  pickRef.current = onPick;

  useEffect(() => {
    map.current = new maplibregl.Map({
      container: el.current!,
      style: {
        version: 8,
        sources: {
          osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, attribution: "© OpenStreetMap" },
        },
        layers: [{ id: "osm", type: "raster", source: "osm", paint: { "raster-saturation": -0.8, "raster-brightness-max": 0.6 } }],
      },
      center: [79.09, 21.15], // Nagpur
      zoom: 8,
    });
    map.current.on("click", (e) => pickRef.current(e.lngLat.lng, e.lngLat.lat));
    return () => map.current?.remove();
  }, []);

  useEffect(() => {
    const m = map.current;
    if (!m || !scene) return;
    const apply = () => {
      if (m.getLayer("scene")) m.removeLayer("scene");
      if (m.getSource("scene")) m.removeSource("scene");
      m.addSource("scene", { type: "raster", tiles: [tileUrl(scene.scene_id, layer)], tileSize: 256, bounds: scene.bbox as any });
      m.addLayer({ id: "scene", type: "raster", source: "scene" });
      m.fitBounds(scene.bbox as any, { padding: 20, duration: 0 });
    };
    m.isStyleLoaded() ? apply() : m.once("load", apply);
  }, [scene?.scene_id, layer]);

  useEffect(() => {
    if (!map.current || !marker) return;
    pin.current ??= new maplibregl.Marker({ color: "#22d3ee" });
    pin.current.setLngLat(marker).addTo(map.current);
  }, [marker]);

  return <div ref={el} className="map" />;
}
