// The map pin with a search box above it: type a place, pick it from the
// list, and the pin jumps there; the pin can still be dragged to the exact
// door (decision §57). The search goes through the Faizy server.
import { Ionicons } from "@expo/vector-icons";
import { useEffect, useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from "react-native";

import type { Api, FoundPlace } from "./api";
import { startFor } from "./geo";
import type { Strings } from "./i18n";
import MapPicker from "./MapPicker";
import type { MapPickerProps } from "./mapTypes";
import { color, radius } from "./theme";

type Props = MapPickerProps & { api: Api; t: Strings; align: { textAlign: "left" | "right" } };

export default function PinPicker({ api, t, align, pin, city, onChange, moveKey }: Props) {
  const [text, setText] = useState("");
  const [places, setPlaces] = useState<FoundPlace[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [jumps, setJumps] = useState(0);

  // Search a moment after the customer stops typing, not on every letter.
  useEffect(() => {
    const query = text.trim();
    if (query.length < 3) return undefined;
    let alive = true;
    const timer = setTimeout(async () => {
      setBusy(true);
      try {
        const found = await api.geoSearch(query, startFor(null, city).center);
        if (alive) { setPlaces(found.places); setFailed(false); }
      } catch {
        if (alive) { setPlaces(null); setFailed(true); }
      }
      if (alive) setBusy(false);
    }, 600);
    return () => { alive = false; clearTimeout(timer); };
  }, [text, city, api]);

  const pick = (place: FoundPlace) => {
    onChange({ lat: place.latitude, lng: place.longitude });
    setJumps(jumps + 1);
    setText("");
    setPlaces(null);
  };

  // Results only count while there is enough text to search for.
  const searching = text.trim().length >= 3;
  const shown = searching ? places : null;

  return (
    <View style={s.gap}>
      <View style={s.box}>
        <Ionicons name="search" size={20} color={color.muted} />
        <TextInput accessibilityLabel={t.placeSearch} value={text} onChangeText={setText} placeholder={t.placeSearch}
          placeholderTextColor={color.muted} autoCorrect={false} returnKeyType="search" style={[s.input, align]} />
        {busy ? <ActivityIndicator color={color.navy} /> : text ? (
          <Pressable accessibilityRole="button" accessibilityLabel={t.cancel} onPress={() => setText("")} hitSlop={10}>
            <Ionicons name="close-circle" size={20} color={color.muted} />
          </Pressable>
        ) : null}
      </View>
      {shown && shown.length > 0 && (
        <View style={s.list}>
          {shown.map((place, index) => (
            <Pressable key={index} accessibilityRole="button" onPress={() => pick(place)}
              style={({ pressed }) => [s.item, pressed && { backgroundColor: color.surface }]}>
              <Ionicons name="location-outline" size={18} color={color.navy} />
              <View style={s.flex}>
                <Text style={[s.name, align]}>{place.name}</Text>
                {place.detail ? <Text style={[s.detail, align]}>{place.detail}</Text> : null}
              </View>
            </Pressable>
          ))}
        </View>
      )}
      {shown && shown.length === 0 && !busy ? <Text style={[s.detail, align]}>{t.placeNone}</Text> : null}
      {failed && searching ? <Text style={[s.detail, align]}>{t.placeFailed}</Text> : null}
      <MapPicker pin={pin} city={city} onChange={onChange} moveKey={moveKey + jumps} />
    </View>
  );
}

const s = StyleSheet.create({
  gap: { gap: 8 },
  flex: { flex: 1 },
  box: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 52, borderRadius: radius.md, backgroundColor: color.white, paddingHorizontal: 14, borderWidth: 1, borderColor: color.inputLine },
  input: { flex: 1, minHeight: 52, fontFamily: "Poppins_400Regular", fontSize: 15, color: color.navy },
  list: { borderWidth: 1, borderColor: color.inputLine, borderRadius: radius.md, backgroundColor: color.white, overflow: "hidden" },
  item: { flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, paddingVertical: 10, minHeight: 48 },
  name: { fontFamily: "Poppins_500Medium", fontSize: 15, color: color.navy },
  detail: { fontFamily: "Poppins_400Regular", fontSize: 13, color: color.muted },
});
