// The first-run tour: five short screens, each read aloud in the assistant's
// voice. The clips are recorded once and shipped with the app, so playing
// them costs nothing and needs no connection (decision §51).
import { Ionicons } from "@expo/vector-icons";
import { createAudioPlayer } from "expo-audio";
import { useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import type { Strings } from "./i18n";
import { color } from "./theme";

const CLIPS = {
  ur: [require("../assets/tour/ur1.mp3"), require("../assets/tour/ur2.mp3"), require("../assets/tour/ur3.mp3"),
    require("../assets/tour/ur4.mp3"), require("../assets/tour/ur5.mp3")],
  en: [require("../assets/tour/en1.mp3"), require("../assets/tour/en2.mp3"), require("../assets/tour/en3.mp3"),
    require("../assets/tour/en4.mp3"), require("../assets/tour/en5.mp3")],
};
const ICONS = ["sparkles", "add-circle", "storefront", "camera", "people"] as const;
export const TOUR_STEPS = CLIPS.ur.length;

export default function Tour({ t, english, onDone }: { t: Strings; english: boolean; onDone: () => void }) {
  const [step, setStep] = useState(0);
  const [inEnglish, setInEnglish] = useState(english);
  const [sound, setSound] = useState(true);

  useEffect(() => {
    if (!sound) return undefined;
    let player: ReturnType<typeof createAudioPlayer> | null = null;
    try {
      player = createAudioPlayer(CLIPS[inEnglish ? "en" : "ur"][step]);
      player.play();
    } catch { /* the words are on screen either way */ }
    return () => { try { player?.pause(); player?.remove(); } catch { /* already gone */ } };
  }, [step, inEnglish, sound]);

  const last = step === TOUR_STEPS - 1;
  const lines = [t.tour1, t.tour2, t.tour3, t.tour4, t.tour5];
  return (
    <View style={s.fill} accessibilityViewIsModal>
      <View style={s.top}>
        <Pressable accessibilityRole="button" onPress={() => setSound(!sound)} style={s.small}>
          <Ionicons name={sound ? "volume-high" : "volume-mute"} size={22} color={color.white} />
        </Pressable>
        <Pressable accessibilityRole="button" onPress={() => setInEnglish(!inEnglish)} style={s.small}>
          <Text style={s.smallText}>{inEnglish ? "اردو" : "English"}</Text>
        </Pressable>
        <View style={s.flex} />
        <Pressable accessibilityRole="button" onPress={onDone} style={s.small}>
          <Text style={s.smallText}>{t.tourSkip}</Text>
        </Pressable>
      </View>
      <View style={s.middle}>
        <View style={s.halo}><Ionicons name={ICONS[step]} size={64} color={color.orange} /></View>
        <Text accessibilityLiveRegion="polite" style={s.line}>{lines[step]}</Text>
      </View>
      <View style={s.dots}>
        {lines.map((_, index) => <View key={index} style={[s.dot, index === step && s.dotOn]} />)}
      </View>
      <Pressable accessibilityRole="button" onPress={() => (last ? onDone() : setStep(step + 1))} style={s.next}>
        <Text style={s.nextText}>{last ? t.tourStart : t.tourNext}</Text>
      </Pressable>
    </View>
  );
}

const s = StyleSheet.create({
  fill: { position: "absolute", top: 0, right: 0, bottom: 0, left: 0, backgroundColor: color.navy, paddingHorizontal: 24, paddingTop: 56, paddingBottom: 36, zIndex: 50 },
  top: { flexDirection: "row", alignItems: "center", gap: 12 },
  flex: { flex: 1 },
  small: { minHeight: 44, minWidth: 44, alignItems: "center", justifyContent: "center", paddingHorizontal: 8 },
  smallText: { fontSize: 15, fontFamily: "Poppins_700Bold", color: color.white },
  middle: { flex: 1, alignItems: "center", justifyContent: "center", gap: 28 },
  halo: { width: 140, height: 140, borderRadius: 70, backgroundColor: "rgba(255,255,255,0.08)", alignItems: "center", justifyContent: "center" },
  line: { fontSize: 22, lineHeight: 36, fontFamily: "Poppins_500Medium", color: color.white, textAlign: "center" },
  dots: { flexDirection: "row", justifyContent: "center", gap: 8, marginBottom: 24 },
  dot: { width: 8, height: 8, borderRadius: 4, backgroundColor: "rgba(255,255,255,0.3)" },
  dotOn: { width: 24, backgroundColor: color.orange },
  next: { minHeight: 56, borderRadius: 999, backgroundColor: color.orange, alignItems: "center", justifyContent: "center" },
  nextText: { fontSize: 17, fontFamily: "Poppins_700Bold", color: color.navy },
});
