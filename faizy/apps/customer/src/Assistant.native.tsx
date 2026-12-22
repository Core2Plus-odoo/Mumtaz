// The speaking assistant (ElevenLabs). It can open screens and fill in a
// request for review. It cannot send one: only the customer's tap on
// Send request calls /api/care/request.
import { ConversationProvider, useConversation } from "@elevenlabs/react-native";
import { useEffect, useState } from "react";
import { PermissionsAndroid, Platform, Pressable, StyleSheet, Text, View } from "react-native";

import { ApiError } from "./api";
import { showableLine } from "./assistantLogic";
import type { AssistantProps, AssistantScreen, FillRequest } from "./assistantTypes";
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
function Talk({ api, t, lang, context, compact, where, onOpenScreen, onFillRequest, onNoteWish, onReturn, onError }: AssistantProps) {
  const [lines, setLines] = useState<{ who: string; text: string }[]>([]);
  const [starting, setStarting] = useState(false);

  const conversation = useConversation({
    clientTools: {
      open_screen: (parameters: { screen: AssistantScreen }) => {
        onOpenScreen(parameters.screen);
        return "opened";
      },
      fill_request: (parameters: FillRequest) => onFillRequest(parameters),
      note_wish: (parameters: { wish: string; city?: string }) => onNoteWish(parameters.wish, parameters.city),
    },
    onConnect: () => conversation.sendContextualUpdate(context),
    onMessage: ({ message, source }: { message: unknown; source: string }) => {
      if (typeof message !== "string" || !message.trim()) return;
      if (!showableLine(message)) return; // never show Hindi script (decision §49)
      setLines((previous) => [...previous.slice(-3), { who: source, text: message }]);
    },
    onError: () => onError("assistant_unavailable"),
  });

  const connected = conversation.status === "connected";

  // The conversation lives at the top of the app, so it carries on while the
  // customer moves between screens. The assistant is told where they are and
  // gets the fresh facts (a family member just added, for instance).
  useEffect(() => {
    if (connected) conversation.sendContextualUpdate(context);
  }, [context]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (connected) conversation.sendContextualUpdate("The customer is now looking at this screen: " + where);
  }, [where]); // eslint-disable-line react-hooks/exhaustive-deps

  const start = async () => {
    setStarting(true);
    setLines([]); // a new conversation starts with a clean transcript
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

  if (compact) {
    if (!connected) return null;
    return (
      <View style={s.bar}>
        <Pressable accessibilityRole="button" onPress={onReturn} style={s.barMain}>
          <Text accessibilityLiveRegion="polite" numberOfLines={1} style={s.barText}>{status}</Text>
        </Pressable>
        <Pressable accessibilityRole="button" onPress={() => conversation.endSession()} style={s.barEnd}>
          <Text style={s.barEndText}>{t.talkEnd}</Text>
        </Pressable>
      </View>
    );
  }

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
  bar: { flexDirection: "row", alignItems: "center", gap: 12, backgroundColor: color.navy, paddingVertical: 10, paddingHorizontal: 16 },
  barMain: { flex: 1, minHeight: 44, justifyContent: "center" },
  barText: { fontSize: 15, fontWeight: "700", color: color.white },
  barEnd: { minHeight: 44, minWidth: 72, borderRadius: 999, alignItems: "center", justifyContent: "center", backgroundColor: color.orange, paddingHorizontal: 16 },
  barEndText: { fontSize: 15, fontWeight: "700", color: color.navy },
});
