# MedSure design system — Archival audit desk

MedSure helps Malaysian patients read a medical bill, correct OCR mistakes, inspect the evidence behind a finding, and prepare a respectful inquiry. The interface should feel like a clear, trustworthy case file—not a hospital marketing site or an AI chatbot.

## Visual direction

- Warm alabaster (`#f7f6f2`) behind white (`#ffffff`) audit sheets; deep charcoal (`#111615`) for primary text.
- Botanical emerald (`#0b3b36`) is the action/brand color. It is **not** a clinical “safe” signal.
- Red is reserved for serious concerns, amber for items worth querying, and green/teal for no-flag states. Every state must also have a text label; color or emoji alone is insufficient.
- Use 1px warm-stone hairlines (`#e4e2dc`), restrained sheet elevation, generous breathing room around explanations, and denser tabular spacing only for charge data.
- No purple/pink gradients, glass effects, AI sparkle motifs, or exaggerated medical symbols.

## Tokens and accessibility

[`frontend/src/globals.css`](../../frontend/src/globals.css) is the source of truth. It maps shadcn's semantic colors to Tailwind 4, including dark-mode counterparts. Do not hardcode new blues in page components. Key light pairs, measured using WCAG relative luminance:

| Text / surface | Contrast |
| --- | ---: |
| Ink on paper | 16.89:1 |
| Ink on card | 18.27:1 |
| White on botanical emerald | 12.40:1 |
| Muted text on paper | 6.69:1 |
| Secondary text on secondary surface | 10.49:1 |

These measured active-text pairs exceed WCAG AA's 4.5:1 normal-text threshold. Disabled action text is intentionally lower contrast and does not carry an actionable state. Focus uses a solid outline; reduced-motion preference suppresses animation. Check actual composed states when adding new variants—these measurements do not certify every screen or the dormant dark theme.

## Typography and rhythm

- Main editorial H1: local **Instrument Serif**, 400 weight and restrained tracking.
- UI controls/headings/body: local **Inter Variable**, chosen for English and Bahasa Malaysia clarity.
- Step numbers, file limits, money, and key figures: local **JetBrains Mono Variable** with tabular numerals; use `.money-data` for aligned monetary columns.
- Spacing rhythm: 4 / 8 / 16 / 24 / 32px. Main cards: 24px padding; data rows may use 12–16px. Keep text blocks at readable width.

## Screen patterns

1. **Upload:** private-hospital-only scope stated plainly, one primary action, file format/size guidance near the picker, and a clearly synthetic sample bill. Do not add a facility selector or suggest GP/government fee coverage.
2. **Review:** original page beside extracted rows; uncertain amounts highlighted; confirmed currency and corrected entries required before private-bill analysis. Maintain the user's edits if validation fails.
3. **Results:** summary counts first, then source-backed item details. Distinguish legal cap, parliamentary finding, advisory benchmark, and unmatched item. The generated explanation is not a legal determination.
4. **Patient package:** English and BM letters clearly separated; copy and download actions stay visible and work with keyboard.

## shadcn/ui adoption order

Core `Button`, `Card`, `Input`, `Table`, `Badge`, `Tabs`, `Dialog`, and `Skeleton` components are installed. Add others **when the screen is migrated**, not all at once:

| Screen | Recommended components |
| --- | --- |
| Upload | `Card`, `RadioGroup`, `Alert`, `Button` |
| Review | `Card`, `Input`, `Label`, `Checkbox`, `Table`, `Select`, `Alert`, `Accordion` |
| Results | `Card`, `Badge`, `Table`, `Alert`, `Accordion`, `Tabs` |
| Package | `Tabs`, `Button`, `Tooltip` |
| Loading / large bill | `Progress`, `Skeleton` |

Install individually from `frontend/` with `npx shadcn@latest add <component>`. `components.json` targets `src/globals.css`, uses JavaScript/JSX, and resolves `@/*` to `src/*`. Preserve the existing review and backend contracts during component migration.

## Current migration gap

The new semantic foundation and primary surfaces are applied, but some legacy screens still contain hardcoded `blue-*`, `gray-*`, and `white` Tailwind utilities. Replace those incrementally with semantic tokens as each component is migrated. The current app has no dark-mode switch, so dark tokens are prepared for future use; legacy hardcoded utilities must be audited before exposing dark mode.
