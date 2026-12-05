# React Bits (vendored)

Components copied from [React Bits](https://reactbits.dev) (`src/ts-default/`, `main` branch, 2026-12-04) by David Haz.
License: **MIT + Commons Clause**. They may be used as part of an application, but they can't be sold or redistributed on their own as a component library.

| Component | Origin | Changes for Koko |
|---|---|---|
| GradientASCII | Backgrounds/GradientASCII | — (background while music is playing) |
| Aurora | Backgrounds/Aurora | — (background for the other states, 80 % opacity) |
| VoicePill | Micro/VoicePill | `reactive="external"` + `getLevel()` (level from the daemon), `active` (controlled from outside), `cancelLabel`, `raf` reset on unmount (StrictMode) |
| ThoughtLine | Micro/ThoughtLine | — |
| ElasticSlider | Components/ElasticSlider | — |
| StatusMark | Micro/StatusMark | — |

Dependencies: `motion`, `@hugeicons/react`, `@hugeicons/core-free-icons`.
