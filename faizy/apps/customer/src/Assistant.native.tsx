// The speaking assistant (ElevenLabs). It can open screens and fill in a
// request for review. It cannot send one: only the customer's tap on
// Send request calls /api/care/request.
import { ConversationProvider, useConversation } from "@elevenlabs/react-native";
import { useState } from "react";
import { PermissionsAndroid, Platform, Pressable, StyleSheet, Text, View } from "react-native";

import { ApiError } from "./api";
import type { AssistantProps, FillRequest } from "./assistantTypes";
import { color } from "./theme";

export default function Assistant(props: AssistantProps) {
  return (
    <ConversationProvider>
      <Talk {...props} />
    </ConversationProvider>
  );
}

async function microphoneAllowed(): Promise<boolean> {
  if (Platform.OS !== "android") return true; // iOS asks by itself on first use
  const result = await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO);
  return result === PermissionsAndroid.RESULTS.GRANTED;
}

// The agent speaks Urdu by default and has an English preset with its own
// first message; the app may only choose between the two (assistant/agent.md).
function Talk({ api, t, lang, context, onOpenScreen, onFillRequest, onError }: AssistantProps) {
  const [lines, setLines] = useState<{ who: string; text: string }[]>([]);
  const [starting, setStarting] = useState(false);

  const conversation = useConversation({
    clientTools: {
      open_screen: (parameters: { screen: "home" | "requests" | "family" | "add_family" }) => {
        onOpenScreen(parameters.screen);
        return "opened";
      },
      fill_request: (parameters: FillRequest) => onFillRequest(parameters),
    },
    onConnect: () => conversation.sendContextualUpdate(context),
    onMessage: ({ message, source }: { message: unknown; source: string }) => {
      if (typeof message !== "string" || !message.trim()) return;
      setLines((previous) => [...previous.slice(-3), { who: source, text: message }]);
    },
    onError: () => onError("assistant_unavailable"),
  });

  const connected = conversation.status === "connected";

  const start = async () => {
    setStarting(true);
    try {
      if (!(await microphoneAllowed())) { onError("mic"); return; }
      const { token } = await api.assistantToken();
      await conversation.startSession({
        conversationToken: token,
        ...(lang === "en" ? { overrides: { agent: { language: "en" } } } : {}),
      });
    } catch (e) {
      onError(e instanceof ApiError ? e.code : "assistant_unavailable");
    } finally {
      setStarting(false);
    }
  };

  const status = !connected
    ? (starting || conversation.status === "connecting" ? t.talkConnecting : t.talkIntro)
    : (conversation.isSpeaking ? t.talkSpeaking : t.talkListening);

  return (
    <View style={s.gap}>
      <Text accessibilityLiveRegion="polite" style={s.status}>{status}</Text>
      {lines.map((line, index) => (
        <Text key={index} style={[s.line, line.who === "user" ? s.mine : s.theirs]}>{line.text}</Text>
      ))}
      {connected ? (
        <View style={s.row}>
          <Pressable accessibilityRole="button" onPress={() => conversation.setMuted(!conversation.isMuted)} style={[s.btn, s.outline]}>
            <Text style={s.btnText}>{conversation.isMuted ? t.talkUnmute : t.talkMute}</Text>
          </Pressable>
          <Pressable accessibilityRole="button" onPress={() => conversation.endSession()} style={[s.btn, s.outline]}>
            <Text style={s.btnText}>{t.talkEnd}</Text>
          </Pressable>
        </View>
      ) : (
        <Pressable accessibilityRole="button" disabled={starting} onPress={start} style={[s.btn, s.fill, starting && s.dim]}>
          <Text style={s.btnText}>{t.talkStart}</Text>
        </Pressable>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  gap: { gap: 12, alignSelf: "stretch" },
  row: { flexDirection: "row", gap: 12 },
  status: { fontSize: 16, lineHeight: 26, textAlign: "center", color: color.navy, fontWeight: "600" },
  line: { fontSize: 15, lineHeight: 24, padding: 12, borderRadius: 14, maxWidth: "88%", color: color.navy },
  mine: { alignSelf: "flex-end", backgroundColor: color.orangeSoft },
  theirs: { alignSelf: "flex-start", backgroundColor: color.surface },
  btn: { flex: 1, minHeight: 56, borderRadius: 999, alignItems: "center", justifyContent: "center", paddingHorizontal: 20 },
  fill: { backgroundColor: color.orange },
  outline: { borderWidth: 2, borderColor: color.navy },
  btnText: { fontSize: 16, fontWeight: "700", color: color.navy },
  dim: { opacity: 0.6 },
});
