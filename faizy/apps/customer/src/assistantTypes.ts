import type { Api } from "./api";
import type { Lang, Strings } from "./i18n";

export type FillRequest = {
  service_name: string; for_whom?: string; city: string; details: string; urgent?: boolean;
};

export type AssistantScreen =
  | "home" | "requests" | "family" | "add_family" | "new_request" | "places" | "schedules" | "profile";

export type AssistantProps = {
  api: Api;
  t: Strings;
  /** App language. English starts the assistant in English; Urdu and Roman Urdu in Urdu. */
  lang: Lang;
  /** Facts the assistant may use: first name, service names, family names. */
  context: string;
  onOpenScreen: (screen: AssistantScreen) => void;
  /** True away from the Talk screen: a live conversation shows as a small bar, an idle one as nothing. */
  compact: boolean;
  /** Name of the screen the customer is looking at, told to the assistant as they move. */
  where: string;
  /** Back to the Talk screen from the small bar. */
  onReturn: () => void;
  /** Fills the draft and shows the review screen. Returns what to tell the assistant. */
  onFillRequest: (values: FillRequest) => string;
  /** Notes something Faizy does not list yet for the team. Returns what to tell the assistant. */
  onNoteWish: (wish: string, city?: string) => Promise<string>;
  onError: (code: string) => void;
};
