// Web and typecheck fallback. The phone build uses Assistant.native.tsx.
import { Text } from "react-native";

import type { AssistantProps } from "./assistantTypes";

export default function Assistant({ t, compact }: AssistantProps) {
  if (compact) return null;
  return <Text style={{ fontSize: 16, lineHeight: 26, textAlign: "center", color: "#1e2842" }}>{t.talkPhoneOnly}</Text>;
}
