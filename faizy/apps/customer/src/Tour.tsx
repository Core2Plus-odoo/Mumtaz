// The app tour (decisions §51 and §56). It walks through the real app: each
// step opens the actual screen, dims it, and puts a pulsing ring round the
// feature being described, while the line is read aloud in the assistant's
// voice. The clips are recorded once and shipped with the app, so playing
// them costs nothing and needs no connection. Urdu is the starting language.
import { Ionicons } from "@expo/vector-icons";
import { createAudioPlayer } from "expo-audio";
import { useEffect, useState } from "react";
import { Animated, Easing, Pressable, StyleSheet, Text, useWindowDimensions, View } from "react-native";

import { Lang, strings } from "./i18n";
import { color } from "./theme";
import { measureTarget, TourRect } from "./tourTargets";

export type TourScreen = "home" | "places" | "schedules" | "requests" | "family" | "profile";

const CLIPS = {
  ur: [require("../assets/tour/ur1.mp3"), require("../assets/tour/ur2.mp3"), require("../assets/tour/ur3.mp3"),
    require("../assets/tour/ur4.mp3"), require("../assets/tour/ur5.mp3"), require("../assets/tour/ur6.mp3"),
    require("../assets/tour/ur7.mp3"), require("../assets/tour/ur8.mp3"), require("../assets/tour/ur9.mp3")],
  en: [require("../assets/tour/en1.mp3"), require("../assets/tour/en2.mp3"), require("../assets/tour/en3.mp3"),
    require("../assets/tour/en4.mp3"), require("../assets/tour/en5.mp3"), require("../assets/tour/en6.mp3"),
    require("../assets/tour/en7.mp3"), require("../assets/tour/en8.mp3"), require("../assets/tour/en9.mp3")],
};

// One stop per line: the screen to open and, where there is one, the part to ring.
export const TOUR_STOPS: { screen: TourScreen; target: string | null }[] = [
  { screen: "home", target: null },
  { screen: "home", target: "talk" },
  { screen: "home", target: "new" },
  { screen: "places", target: null },
  { screen: "schedules", target: null },
  { screen: "requests", target: "tab_requests" },
  { screen: "family", target: "tab_family" },
  { screen: "profile", target: "tab_profile" },
  { screen: "home", target: null },
];
export const TOUR_STEPS = TOUR_STOPS.length;

const PAD = 8;
const DIM = "rgba(20, 27, 46, 0.74)";
const DIM_LIGHT = "rgba(20, 27, 46, 0.28)";

export default function Tour({ lang, onGo, onDone }: { lang: Lang; onGo: (screen: TourScreen) => void; onDone: () => void }) {
  const [step, setStep] = useState(0);
  const [inEnglish, setInEnglish] = useState(false);
  const [sound, setSound] = useState(true);
  // Where the ringed part is, and for which step: a new step starts with no ring.
  const [found, setFound] = useState<{ step: number; rect: TourRect } | null>(null);
  const window = useWindowDimensions();
  const [pulse] = useState(() => new Animated.Value(0));

  // Words on screen follow the voice: Urdu by default (Roman Urdu if that is the app's language), or English.
  const t = inEnglish ? strings.en : lang === "ro" ? strings.ro : strings.ur;
  const lines = [t.tour1, t.tour2, t.tour3, t.tour4, t.tour5, t.tour6, t.tour7, t.tour8, t.tour9];
  const stop = TOUR_STOPS[step];

  useEffect(() => {
    if (!sound) return undefined;
    let player: ReturnType<typeof createAudioPlayer> | null = null;
    try {
      player = createAudioPlayer(CLIPS[inEnglish ? "en" : "ur"][step]);
      player.play();
    } catch { /* the words are on screen either way */ }
    return () => { try { player?.pause(); player?.remove(); } catch { /* already gone */ } };
  }, [step, inEnglish, sound]);

  // Open the real screen, then find the part to ring. The screen may still be
  // loading, so look a few times before giving up and showing it unringed.
  useEffect(() => {
    let alive = true;
    onGo(stop.screen);
    if (!stop.target) return undefined;
    const target = stop.target;
    let tries = 0;
    const look = async () => {
      const seen = await measureTarget(target);
      if (!alive) return;
      if (seen && seen.y >= 0 && seen.y + seen.height <= window.height) setFound({ step, rect: seen });
      else if (++tries < 8) timer = setTimeout(look, 300);
    };
    let timer = setTimeout(look, 350);
    return () => { alive = false; clearTimeout(timer); };
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(pulse, { toValue: 1, duration: 800, easing: Easing.inOut(Easing.quad), useNativeDriver: true }),
      Animated.timing(pulse, { toValue: 0, duration: 800, easing: Easing.inOut(Easing.quad), useNativeDriver: true }),
    ]));
    loop.start();
    return () => loop.stop();
  }, [pulse]);

  const last = step === TOUR_STEPS - 1;
  const rect = found && found.step === step ? found.rect : null;
  const hole = rect && {
    x: Math.max(rect.x - PAD, 0), y: Math.max(rect.y - PAD, 0),
    width: Math.min(rect.width + 2 * PAD, window.width), height: rect.height + 2 * PAD,
  };
  // A stop with nothing to ring shows the whole real screen, lightly dimmed;
  // the welcome and the goodbye are dimmed fully so the words stand out.
  const plain = step === 0 || last;
  // The words sit at the bottom, or at the top when the ringed part is low on the screen.
  const cardOnTop = Boolean(hole && hole.y > window.height / 2);

  return (
    <View style={s.fill} accessibilityViewIsModal>
      {hole ? (
        <>
          <View style={[s.dim, { top: 0, left: 0, right: 0, height: hole.y }]} />
          <View style={[s.dim, { top: hole.y, left: 0, width: hole.x, height: hole.height }]} />
          <View style={[s.dim, { top: hole.y, left: hole.x + hole.width, right: 0, height: hole.height }]} />
          <View style={[s.dim, { top: hole.y + hole.height, left: 0, right: 0, bottom: 0 }]} />
          <Animated.View pointerEvents="none" style={[s.ring, {
            top: hole.y, left: hole.x, width: hole.width, height: hole.height,
            opacity: pulse.interpolate({ inputRange: [0, 1], outputRange: [1, 0.55] }),
            transform: [{ scale: pulse.interpolate({ inputRange: [0, 1], outputRange: [1, 1.06] }) }],
          }]} />
        </>
      ) : (
        <View style={[s.dim, s.whole, { backgroundColor: plain ? DIM : DIM_LIGHT }]} />
      )}

      <View style={[s.card, plain ? s.cardMiddle : cardOnTop ? s.cardTop : s.cardBottom]}>
        <View style={s.bar}>
          <Pressable accessibilityRole="button" accessibilityLabel={sound ? "Sound on" : "Sound off"} onPress={() => setSound(!sound)} style={s.small}>
            <Ionicons name={sound ? "volume-high" : "volume-mute"} size={22} color={color.navy} />
          </Pressable>
          <Pressable accessibilityRole="button" onPress={() => setInEnglish(!inEnglish)} style={s.small}>
            <Text style={s.smallText}>{inEnglish ? "اردو" : "English"}</Text>
          </Pressable>
          <View style={s.flex} />
          <Text style={s.count}>{step + 1} / {TOUR_STEPS}</Text>
          <Pressable accessibilityRole="button" onPress={onDone} style={s.small}>
            <Text style={s.smallText}>{t.tourSkip}</Text>
          </Pressable>
        </View>
        <Text accessibilityLiveRegion="polite" style={s.line}>{lines[step]}</Text>
        <View style={s.dots}>
          {lines.map((_, index) => <View key={index} style={[s.dot, index === step && s.dotOn]} />)}
        </View>
        <View style={s.buttons}>
          {step > 0 && (
            <Pressable accessibilityRole="button" onPress={() => setStep(step - 1)} style={[s.btn, s.back]}>
              <Text style={s.backText}>{t.tourBack}</Text>
            </Pressable>
          )}
          <Pressable accessibilityRole="button" onPress={() => (last ? onDone() : setStep(step + 1))} style={[s.btn, s.next]}>
            <Text style={s.nextText}>{last ? t.tourStart : t.tourNext}</Text>
          </Pressable>
        </View>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  fill: { position: "absolute", top: 0, right: 0, bottom: 0, left: 0, zIndex: 50 },
  dim: { position: "absolute", backgroundColor: DIM },
  whole: { top: 0, right: 0, bottom: 0, left: 0 },
  ring: { position: "absolute", borderWidth: 3, borderColor: color.orange, borderRadius: 18 },
  card: { position: "absolute", left: 16, right: 16, backgroundColor: color.white, borderRadius: 20, padding: 16, gap: 12, elevation: 8,
    shadowColor: "#000", shadowOpacity: 0.2, shadowRadius: 12, shadowOffset: { width: 0, height: 4 } },
  cardBottom: { bottom: 28 },
  cardTop: { top: 52 },
  cardMiddle: { top: "30%" },
  bar: { flexDirection: "row", alignItems: "center", gap: 4 },
  flex: { flex: 1 },
  small: { minHeight: 44, minWidth: 44, alignItems: "center", justifyContent: "center", paddingHorizontal: 8 },
  smallText: { fontSize: 14, fontFamily: "Poppins_600SemiBold", color: color.navy },
  count: { fontSize: 13, fontFamily: "Poppins_500Medium", color: color.muted },
  line: { fontSize: 18, lineHeight: 30, fontFamily: "Poppins_500Medium", color: color.navy, textAlign: "center" },
  dots: { flexDirection: "row", justifyContent: "center", gap: 6 },
  dot: { width: 7, height: 7, borderRadius: 4, backgroundColor: color.line },
  dotOn: { width: 20, backgroundColor: color.orange },
  buttons: { flexDirection: "row", gap: 10 },
  btn: { flex: 1, minHeight: 52, borderRadius: 999, alignItems: "center", justifyContent: "center" },
  back: { flex: 0, flexBasis: "auto", minWidth: 104, paddingHorizontal: 22, borderWidth: 1, borderColor: color.inputLine },
  backText: { fontSize: 16, fontFamily: "Poppins_600SemiBold", color: color.navy },
  next: { backgroundColor: color.orange },
  nextText: { fontSize: 16, fontFamily: "Poppins_700Bold", color: color.navy },
});
