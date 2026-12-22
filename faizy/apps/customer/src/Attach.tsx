// Photos, a voice note and a file are added in the phone app. On the web
// there is nothing to pick from, so this shows nothing.
import type { Pending } from "./attach";
import type { Strings } from "./i18n";

type Align = { textAlign: "left" | "right"; writingDirection: "ltr" | "rtl" };
export type AttachProps = { items: Pending[]; onChange: (items: Pending[]) => void; t: Strings; rtl: boolean; align: Align };

export default function Attach(_props: AttachProps) { return null; }
