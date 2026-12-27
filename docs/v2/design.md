# Playground design notes

- **Tone**: warm paper background (`#faf7f2`), a serif display face for names (Fraunces, falls back to
  Georgia) and a plain sans for everything else. Each character page takes its colours from its YAML `theme`
  (`--c-primary`, `--c-accent`, `--c-bg`, `--c-ink`); shared tokens live in `web/src/styles/index.css`.
- **Avatars** (`web/src/avatars/`): hand-written layered SVG built from simple shapes (body, head, hair,
  face, accessory), invented looks, no likeness of real people. States: idle (slow bob, blinking), listening
  (leans in), thinking (eyes up, three dots), talking (mouth opens with the reply's audio level from a Web
  Audio analyser), happy (verified or action committed), confused (refusal or guard block). Signature moves:
  Verity's clipboard tap, Gina's pizza-slice flip, Meera's tooth sparkle, Alistair's dignified lean, Max's
  screwdriver spin. `prefers-reduced-motion` turns animation off (Framer Motion `useReducedMotion` + CSS).
- **Flow**: home cards -> "Before you start" (what the mic does, voice picker, demo customer cards with fake
  details, Meera's trick mode) -> conversation (captions, try-saying chips, type box, mute, end) -> end summary.
  Mic denied: a plain explanation with "Try again" and "Type instead".
- **Under the hood**: plain words for every tool call, verification, refusal (with "same reply every time"),
  the guard decision and the reply time. It never shows tool results or blocked text.
- **Privacy line** on every page (`PrivacyLine`): fictional businesses, fake data, no audio stored, transcripts
  kept 7 days.
- **Accessibility**: avatars have `role="img"` and a descriptive label with the mood; captions and the
  under-the-hood panel are `aria-live="polite"`; visible focus ring in the accent colour.
