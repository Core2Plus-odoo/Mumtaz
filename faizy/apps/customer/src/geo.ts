// Where to centre the map before a pin exists. Approximate city centres;
// the customer drags the pin to the exact house. No geocoding service is
// called, so nothing about the customer leaves the app to place the map.
export type LatLng = { lat: number; lng: number };

const cities: Record<string, LatLng> = {
  karachi: { lat: 24.8607, lng: 67.0011 },
  lahore: { lat: 31.5204, lng: 74.3587 },
  islamabad: { lat: 33.6844, lng: 73.0479 },
  rawalpindi: { lat: 33.5651, lng: 73.0169 },
  faisalabad: { lat: 31.4504, lng: 73.135 },
  multan: { lat: 30.1575, lng: 71.5249 },
  peshawar: { lat: 34.0151, lng: 71.5249 },
  quetta: { lat: 30.1798, lng: 66.975 },
  hyderabad: { lat: 25.396, lng: 68.3578 },
  sialkot: { lat: 32.4945, lng: 74.5229 },
  gujranwala: { lat: 32.1877, lng: 74.1945 },
};

export const PAKISTAN: LatLng = { lat: 30.3753, lng: 69.3451 };

/** A starting point and zoom for the map: the pin, else the city, else Pakistan. */
export function startFor(pin: LatLng | null, city: string): { center: LatLng; zoom: number } {
  if (pin) return { center: pin, zoom: 17 };
  const known = cities[city.trim().toLowerCase()];
  return known ? { center: known, zoom: 12 } : { center: PAKISTAN, zoom: 5 };
}

export function validPin(pin: LatLng | null): pin is LatLng {
  return !!pin && Math.abs(pin.lat) <= 90 && Math.abs(pin.lng) <= 180 && !(pin.lat === 0 && pin.lng === 0);
}

export function mapsLink(pin: LatLng): string {
  return "https://www.google.com/maps?q=" + pin.lat.toFixed(7) + "," + pin.lng.toFixed(7);
}

/** The Leaflet page shown inside the map. OpenStreetMap tiles, attribution kept. */
export function leafletHtml(center: LatLng, zoom: number, pin: LatLng | null): string {
  const start = JSON.stringify({ center, zoom, pin });
  return `<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>html,body,#m{height:100%;margin:0}</style></head><body><div id="m"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
var s=${start};
var map=L.map('m',{zoomControl:true}).setView([s.center.lat,s.center.lng],s.zoom);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap contributors'}).addTo(map);
var marker=null;
function send(ll){var m={lat:ll.lat,lng:ll.lng};if(window.ReactNativeWebView){window.ReactNativeWebView.postMessage(JSON.stringify(m));}}
function place(ll,pan){if(!marker){marker=L.marker(ll,{draggable:true}).addTo(map);marker.on('dragend',function(){send(marker.getLatLng());});}else{marker.setLatLng(ll);}if(pan){map.setView(ll,Math.max(map.getZoom(),17));}}
if(s.pin){place([s.pin.lat,s.pin.lng],false);}
map.on('click',function(e){place(e.latlng,false);send(e.latlng);});
window.faizyMoveTo=function(lat,lng){place([lat,lng],true);send({lat:lat,lng:lng});};
</script></body></html>`;
}
