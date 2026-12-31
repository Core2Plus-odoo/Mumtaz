// Faizy design tokens. One place for colour, type, shape, space and motion.
// Orange is for fills with navy text, never text on white; use orangeDeep for
// orange marks on white and orangeInk for orange text on a peach tint.
export const color = {
  navy: "#1e2842", navySoft: "#e8ebf2", orange: "#f69e22", orangeSoft: "#fdecd0", white: "#ffffff", page: "#f5f6f8",
  surface: "#f2f4f7", line: "#e4e7ec", muted: "#5b6474", ok: "#1b5e37", okSoft: "#dff3e6",
  // On the navy header.
  onNavyMuted: "#c9cedb", onNavySoft: "#dfe3ec", navyRaised: "#2b3961", navySunk: "#263257",
  // Orange family.
  orangeDeep: "#bd6800", orangeInk: "#9a5000", peach: "#ffe9c7", peachTint: "#fde8d7", peachLine: "#f6c9a4",
  peachPaper: "#fffaf5", peachInk: "#6b4a1a",
  // Neutrals.
  inputLine: "#d0d5dd", outline: "#c4cad4", track: "#aab2bf", headFill: "#f6f7fa", tagFill: "#e3e8f4", tagSoft: "#f1f1f1",
  shadow: "#101828", danger: "#b42318",
  // Notices.
  warnFill: "#fef6e7", warnLine: "#f8d9a0", infoFill: "#eef1f7", infoLine: "#d8deea",
};

/** Category tints, in order, and the icon or text colour that reads on each. */
export const tints = ["#ffe9c7", "#dfe8ff", "#d8f5e3", "#ffdfe9", "#d9f1fb", "#eae2ff"];
export const inks: Record<string, string> = {
  "#ffe9c7": "#9a5000", "#dfe8ff": "#2450c4", "#d8f5e3": "#11794a", "#ffdfe9": "#b81f58",
  "#d9f1fb": "#0a6c80", "#eae2ff": "#5b37cf", "#fde8d7": "#9a5000", "#e3e8f4": "#2450c4",
};

/** Corner radius. Circles use half their size instead. */
export const radius = { sm: 8, md: 12, lg: 16, xl: 20, pill: 999 };

/** Type sizes. Poppins throughout: 400 body, 500 labels, 600 titles, 700 display. */
export const type = { micro: 11, caption: 12, small: 13, body: 14, bodyLg: 15, input: 16, title: 20, heading: 22, display: 24 };

/** Spacing steps for gaps and padding. An 8-point grid: every step is a multiple of 8,
    and 4 is the one half step, for small gaps such as an icon beside its label.
    The older names are kept so nothing else has to change; several now share a value. */
export const space = { xxs: 4, xs: 4, sm: 8, md: 8, lg: 16, xl: 16, xxl: 24, xxxl: 24, huge: 32 };

/** Screens and steps ease in over this many milliseconds. */
export const motion = { enter: 260 };

/** Smallest height for anything tappable. */
export const touch = 48;
