// Browser build: the same Leaflet map, drawn straight into the page.
import { useEffect, useRef } from "react";
import { View } from "react-native";

import { startFor } from "./geo";
import type { MapPickerProps } from "./mapTypes";

const LEAFLET = "https://unpkg.com/leaflet@1.9.4/dist/";

function loadLeaflet(): Promise<any> {
  const w = window as any;
  if (w.L) return Promise.resolve(w.L);
  if (!document.querySelector('link[data-leaflet]')) {
    const css = document.createElement("link");
    css.rel = "stylesheet"; css.href = LEAFLET + "leaflet.css"; css.setAttribute("data-leaflet", "1");
    document.head.appendChild(css);
  }
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = LEAFLET + "leaflet.js";
    script.onload = () => resolve(w.L);
    script.onerror = reject;
    document.head.appendChild(script);
  });
}

export default function MapPicker({ pin, city, onChange, moveKey }: MapPickerProps) {
  const box = useRef<any>(null);
  const state = useRef<{ map: any; marker: any; L: any }>({ map: null, marker: null, L: null });
  const changed = useRef(onChange);
  useEffect(() => { changed.current = onChange; }, [onChange]);

  useEffect(() => {
    let alive = true;
    loadLeaflet().then((L) => {
      if (!alive || !box.current) return;
      const start = startFor(pin, city);
      const map = L.map(box.current).setView([start.center.lat, start.center.lng], start.zoom);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: "&copy; OpenStreetMap contributors",
      }).addTo(map);
      state.current = { map, marker: null, L };
      const place = (ll: any) => {
        const st = state.current;
        if (!st.marker) {
          st.marker = L.marker(ll, { draggable: true }).addTo(map);
          st.marker.on("dragend", () => { const p = st.marker.getLatLng(); changed.current({ lat: p.lat, lng: p.lng }); });
        } else st.marker.setLatLng(ll);
      };
      (state.current as any).place = place;
      if (pin) place([pin.lat, pin.lng]);
      map.on("click", (e: any) => { place(e.latlng); changed.current({ lat: e.latlng.lat, lng: e.latlng.lng }); });
    }).catch(() => { /* no map in this browser; the rest of the form still works */ });
    return () => { alive = false; state.current.map?.remove(); state.current = { map: null, marker: null, L: null }; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [city]);

  useEffect(() => {
    const st = state.current as any;
    if (moveKey && pin && st.map && st.place) { st.place([pin.lat, pin.lng]); st.map.setView([pin.lat, pin.lng], 17); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moveKey]);

  return <View ref={box} style={{ height: 260, borderRadius: 16, overflow: "hidden", backgroundColor: "#e9e6e7" }} />;
}
