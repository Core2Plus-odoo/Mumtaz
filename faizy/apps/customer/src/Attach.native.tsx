// Add photos, a voice note or a file to a request. Everything stays on the
// phone until the request is sent; then the app uploads each one.
import Ionicons from "@expo/vector-icons/Ionicons";
import * as DocumentPicker from "expo-document-picker";
import {
  createAudioPlayer, RecordingPresets, requestRecordingPermissionsAsync, setAudioModeAsync, useAudioRecorder,
} from "expo-audio";
import * as ImagePicker from "expo-image-picker";
import { useEffect, useRef, useState } from "react";
import { Image, Pressable, StyleSheet, Text, View } from "react-native";

import { addPending, AttachKind, clock, Pending, pendingKey, roomFor, VOICE_MAX_SECONDS } from "./attach";
import type { AttachProps } from "./Attach";
import { color, radius, touch, type } from "./theme";

export default function Attach({ items, onChange, t, rtl, align }: AttachProps) {
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY);
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [note, setNote] = useState("");
  const startedAt = useRef(0);
  const latest = useRef(items);
  useEffect(() => { latest.current = items; }, [items]);
  const elapsed = useRef(0);
  const player = useRef<ReturnType<typeof createAudioPlayer> | null>(null);
  useEffect(() => () => { try { player.current?.remove(); } catch { /* already gone */ } }, []);

  const add = (picked: Pending[]) => onChange(addPending(latest.current, picked));
  const remove = (key: string) => onChange(latest.current.filter((item) => item.key !== key));

  const stopVoice = async () => {
    if (!startedAt.current) return;
    const length = Math.max(1, elapsed.current);
    startedAt.current = 0;
    setRecording(false);
    try {
      await recorder.stop();
      await setAudioModeAsync({ allowsRecording: false });
      if (recorder.uri) add([{ key: pendingKey(), kind: "voice", uri: recorder.uri, name: "voice-note.m4a", mime: "audio/mp4", seconds: length }]);
    } catch { setNote(t.attachFailed); }
  };
  // Count up while recording, and stop at the limit.
  useEffect(() => {
    if (!recording) return undefined;
    const tick = setInterval(() => {
      const now = Math.round((Date.now() - startedAt.current) / 1000);
      elapsed.current = now;
      setSeconds(now);
      if (now >= VOICE_MAX_SECONDS) stopVoice();
    }, 500);
    return () => clearInterval(tick);
  }, [recording]); // eslint-disable-line react-hooks/exhaustive-deps

  const startVoice = async () => {
    setNote("");
    try {
      if (!(await requestRecordingPermissionsAsync()).granted) { setNote(t.err_mic); return; }
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await recorder.prepareToRecordAsync();
      recorder.record();
      startedAt.current = Date.now();
      elapsed.current = 0;
      setSeconds(0);
      setRecording(true);
    } catch { setNote(t.attachFailed); }
  };

  const pickPhotos = async () => {
    setNote("");
    try {
      const result = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ["images"], allowsMultipleSelection: true, selectionLimit: roomFor(latest.current, "photo"), quality: 0.6,
      });
      if (result.canceled) return;
      add(result.assets.map((asset, i) => ({
        key: pendingKey(), kind: "photo" as AttachKind, uri: asset.uri,
        name: asset.fileName ?? `photo-${i + 1}.jpg`, mime: asset.mimeType ?? "image/jpeg",
      })));
    } catch { setNote(t.attachFailed); }
  };

  const pickFile = async () => {
    setNote("");
    try {
      const result = await DocumentPicker.getDocumentAsync({ type: "application/pdf", copyToCacheDirectory: true, multiple: false });
      if (result.canceled) return;
      const asset = result.assets[0];
      if ((asset.size ?? 0) > 10 * 1024 * 1024) { setNote(t.err_attachment_too_big); return; }
      add([{ key: pendingKey(), kind: "file", uri: asset.uri, name: asset.name, mime: "application/pdf" }]);
    } catch { setNote(t.attachFailed); }
  };

  const play = (uri: string) => {
    try {
      player.current?.remove();
      player.current = createAudioPlayer({ uri });
      player.current.play();
    } catch { /* nothing to play */ }
  };

  const voiceFull = roomFor(items, "voice") === 0;
  const photos = items.filter((item) => item.kind === "photo");
  const others = items.filter((item) => item.kind !== "photo");
  return (
    <View style={st.gap}>
      <Text style={[st.hint, align]}>{t.attachHint}</Text>
      <View style={[st.row, rtl && st.rtl]}>
        <Add icon={recording ? "stop" : "mic-outline"} label={recording ? clock(seconds) : t.attachVoice} on={recording}
          off={!recording && voiceFull} onPress={recording ? stopVoice : startVoice} />
        <Add icon="image-outline" label={t.attachPhoto} off={recording || roomFor(items, "photo") === 0} onPress={pickPhotos} />
        <Add icon="document-outline" label={t.attachFile} off={recording || roomFor(items, "file") === 0} onPress={pickFile} />
      </View>
      {note ? <Text style={[st.note, align]}>{note}</Text> : null}
      {others.map((item) => (
        <View key={item.key} style={[st.item, rtl && st.rtl]}>
          {item.kind === "voice" ? (
            <Pressable accessibilityRole="button" accessibilityLabel={t.attachPlay} onPress={() => play(item.uri)} style={st.play}>
              <Ionicons name="play" size={18} color={color.white} />
            </Pressable>
          ) : <View style={st.fileIcon}><Ionicons name="document-text-outline" size={20} color={color.navy} /></View>}
          <View style={st.flex}>
            <Text style={[st.name, align]} numberOfLines={1}>{item.kind === "voice" ? t.attachVoiceNote : item.name}</Text>
            {item.seconds ? <Text style={[st.hint, align]}>{clock(item.seconds)}</Text> : null}
          </View>
          <Pressable accessibilityRole="button" onPress={() => remove(item.key)} hitSlop={10}>
            <Text style={st.remove}>{t.removeSaved}</Text>
          </Pressable>
        </View>
      ))}
      {photos.length > 0 && (
        <View style={[st.photos, rtl && st.rtl]}>
          {photos.map((item) => (
            <View key={item.key}>
              <Image source={{ uri: item.uri }} style={st.photo} accessibilityLabel={item.name} />
              <Pressable accessibilityRole="button" accessibilityLabel={t.removeSaved} onPress={() => remove(item.key)} hitSlop={8} style={st.x}>
                <Ionicons name="close" size={16} color={color.white} />
              </Pressable>
            </View>
          ))}
        </View>
      )}
    </View>
  );
}

function Add({ icon, label, onPress, on, off }: { icon: keyof typeof Ionicons.glyphMap; label: string; onPress: () => void; on?: boolean; off?: boolean }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ disabled: Boolean(off) }} disabled={off}
      onPress={onPress} style={({ pressed }) => [st.add, on && st.addOn, off && st.addOff, pressed && st.pressed]}>
      <Ionicons name={icon} size={20} color={on ? color.white : color.navy} />
      <Text style={[st.addText, on && { color: color.white }]} numberOfLines={1}>{label}</Text>
    </Pressable>
  );
}

const st = StyleSheet.create({
  gap: { gap: 10 },
  flex: { flex: 1 },
  row: { flexDirection: "row", gap: 8 },
  rtl: { flexDirection: "row-reverse" },
  hint: { fontSize: type.small, fontFamily: "Poppins_400Regular", color: color.muted },
  note: { fontSize: type.small, fontFamily: "Poppins_500Medium", color: color.danger },
  add: { flex: 1, minHeight: 48, borderRadius: radius.md, borderWidth: 1, borderColor: color.outline, backgroundColor: color.white, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, paddingHorizontal: 6 },
  addOn: { backgroundColor: color.danger, borderColor: color.danger },
  addOff: { opacity: 0.45 },
  pressed: { opacity: 0.85 },
  addText: { fontSize: type.small, fontFamily: "Poppins_600SemiBold", color: color.navy },
  item: { flexDirection: "row", alignItems: "center", gap: 10, backgroundColor: color.white, borderWidth: 1, borderColor: color.line, borderRadius: radius.md, paddingVertical: 8, paddingHorizontal: 12 },
  play: { width: touch, height: touch, borderRadius: touch / 2, backgroundColor: color.navy, alignItems: "center", justifyContent: "center" },
  fileIcon: { width: touch, height: touch, borderRadius: touch / 2, backgroundColor: color.navySoft, alignItems: "center", justifyContent: "center" },
  name: { fontSize: type.body, fontFamily: "Poppins_600SemiBold", color: color.navy },
  remove: { fontSize: type.small, fontFamily: "Poppins_600SemiBold", color: color.muted, textDecorationLine: "underline" },
  photos: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
  photo: { width: 84, height: 84, borderRadius: radius.md, backgroundColor: color.navySoft },
  x: { position: "absolute", top: -6, right: -6, width: 26, height: 26, borderRadius: 13, backgroundColor: color.navy, alignItems: "center", justifyContent: "center" },
});
