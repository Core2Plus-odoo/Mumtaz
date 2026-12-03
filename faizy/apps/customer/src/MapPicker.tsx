// Phone build: Leaflet + OpenStreetMap inside a WebView.
import React, { useEffect, useMemo, useRef } from "react";
import { View } from "react-native";
import { WebView as RawWebView } from "react-native-webview";
import type { WebViewMessageEvent } from "react-native-webview";

import { leafletHtml, startFor } from "./geo";
import type { MapPickerProps } from "./mapTypes";

// react-native-webview's class typings clash with this React version's JSX
// types (every prop resolves to never). The runtime component is fine; only
// the props we use are typed here.
type WebHandle = { injectJavaScript: (script: string) => void };
type WebProps = {
  ref?: React.Ref<WebHandle>; originWhitelist: string[]; source: { html: string };
  onMessage: (event: WebViewMessageEvent) => void;
};
const WebView = RawWebView as unknown as React.ComponentType<WebProps>;

export default function MapPicker({ pin, city, onChange, moveKey }: MapPickerProps) {
  const ref = useRef<WebHandle>(null);
  // The page is built once per city; later pin moves go in by script, so the
  // map does not reload and lose the customer's zoom.
  const html = useMemo(() => {
    const start = startFor(pin, city);
    return leafletHtml(start.center, start.zoom, pin);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [city]);

  useEffect(() => {
    if (moveKey && pin) ref.current?.injectJavaScript(`window.faizyMoveTo(${pin.lat},${pin.lng});true;`);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moveKey]);

  return (
    <View style={{ height: 260, borderRadius: 16, overflow: "hidden" }}>
      <WebView
        ref={ref}
        originWhitelist={["*"]}
        source={{ html }}
        onMessage={(event) => {
          try {
            const next = JSON.parse(event.nativeEvent.data);
            if (typeof next.lat === "number" && typeof next.lng === "number") onChange(next);
          } catch { /* not ours */ }
        }}
      />
    </View>
  );
}
