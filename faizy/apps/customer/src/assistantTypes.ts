import type { Api } from "./api";
import type { Strings } from "./i18n";

export type FillRequest = {
  service_name: string; for_whom?: string; city: string; details: string; urgent?: boolean;
};

export type AssistantProps = {
  api: Api;
  t: Strings;
  /** Facts the assistant may use: first name, service names, family names. */
  context: string;
  onOpenScreen: (screen: "home" | "requests" | "family" | "add_family") => void;
  /** Fills the draft and shows the review screen. Returns what to tell the assistant. */
  onFillRequest: (values: FillRequest) => string;
  onError: (code: string) => void;
};
