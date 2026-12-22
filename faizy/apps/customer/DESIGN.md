# FAIZY customer app: design reference

One page. If a screen needs something that is not here, add it here first.

## Tokens (`src/theme.ts`)

| Token | Values | Use |
|---|---|---|
| `color` | navy, orange, white, page, surface, line, muted, ok, danger, plus the on-navy, orange and neutral families | Every colour. No hex values in `App.tsx`. |
| `tints` / `inks` | six pastel fills, each with the icon or text colour that reads on it | Categories, suggestion cards, icon circles. Use `tintFor(i)` and `inkFor(tint)`. |
| `radius` | sm 8, md 12, lg 16, xl 20, pill | Corners. Circles use half their size. |
| `type` | micro 11, caption 12, small 13, body 14, bodyLg 15, input 16, title 20, heading 22, display 24 | Font sizes. Poppins: 400 body, 500 labels, 600 titles, 700 display. |
| `space` | 2, 4, 6, 8, 12, 16, 20, 24, 32 | Gaps and padding. Styles write the number; keep it on this scale. |
| `motion.enter` | 260 ms | Screen and step entrance. Skipped under reduced motion. |
| `touch` | 44 | Smallest height of anything tappable (or use `hitSlop` to reach it). |

Colour rules: orange is a fill with navy text. Orange marks on white use
`orangeDeep`; orange text on a peach tint uses `orangeInk`. Body text is navy
or `muted`, both above 4.5:1 on the page.

## Components (`App.tsx`)

| Component | What it is | States and variants |
|---|---|---|
| `Btn` | The action at the foot of a screen | solid, `outline`; pressed; `busy` |
| `LinkBtn` | A text action | default, `small`; pressed |
| `Field` | Text input | single line, `multiline`, `secure`; focused; `error`; `hint`; label optional |
| `Chip` | A selectable option | off, on; optional icon |
| `Tag` | A read-only label | default, `soft` |
| `Row` | A line in a `listCard`: left mark, title, optional second line, arrow | `first` (no top line), `accent` arrow; pressed |
| `IconCircle` | An icon on a tint | any size; ink follows the tint |
| `Stat` | A number with a label | pressed |
| `Progress` | Steps done of steps total | one |
| `Person` | A family member to pick | off, on |
| `Notice` | A message in the flow | error, `soft` information |
| `Header` | Navy bar with back and title | with or without back |
| `Tab` | Bottom navigation item | off, on |
| `LangSwitch` | English, Urdu, Roman Urdu | full, `mini`, `dark` |
| `OrderCard`, `Steps`, `Line`, `Evidence`, `Empty` | Request summary, its progress, a label-value line, proof image, empty state | as written |

## Patterns

- **A screen**: `Header`, then `s.pad` (20 side padding, 20 between blocks).
- **A list**: `s.listCard` holding `Row`s. One line per item; a second line only when it helps choose.
- **A choice from many**: a grid of tinted tiles first, then rows.
- **A long form**: one question per step with `Progress`, the action fixed at the foot.
- **Urdu**: every row and text takes `rtl` and `align`; arrows flip.

## Accessibility

Every `Pressable` has a role. Text meets 4.5:1. Nothing depends on colour
alone: selected chips also show a tick. Motion respects the phone's setting.
