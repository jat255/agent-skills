# UI restraint checklist

Use this list to review a screen, component, or UI diff. For each row, record pass or the specific element that fails, with its file and line.

| Check | Pass | Fail |
| --- | --- | --- |
| Motivation | Every animation, gradient, border, and shadow shows state or hierarchy. | It exists because the screen "looked too plain". |
| Eyebrows | Monospace and numbering appear only on code, terminal output, IDs, or serial numbers. | `01 // OVERVIEW - ACTIVE` above a heading. |
| Status | Badges and status pills appear only for states that are not the default and that matter. Animation only during a running process. | Pulsing green dot on a static item; `Verified` on an internal app; `System ready`. |
| Leakage | Copy is about the person's task. | Copy names the stack, the architecture, the brief, server state, or a database field. |
| Copy voice | Plain nouns and verbs. Headings name things; buttons name actions. | Elevate, unleash, supercharge, seamless, intuitive, empower. Taglines on a login screen. Hint text that repeats a button. Instructions as disabled-button labels. |
| Containers | Whitespace, rules, and type scale give structure. Cards only for objects the person acts on as a unit. | Cards in cards; a grid of identical bordered cards; tabs or "fingernail" notches on cards. |
| Palette | Neutrals plus one accent from the domain or brand. Solid fills. | Indigo/violet default, diagonal gradients, aurora blobs, glassmorphism blur. |
| Second-order default | Visual style suits the domain and medium. | Cream background, editorial serif with a mono pair, terracotta/sage, `//` on headings, on a product unrelated to print or craft. |
| Icons | One set, one weight, used where it makes a control easier to recognize. | Emoji in headings, navigation, buttons, or bullet points. |

## Severity, for review-pr and similar review passes

- **MEDIUM:** leakage of implementation, prompt, or database detail into user-facing copy; a status badge that misstates state (shows `Live` or `Synced` when nothing is live or synced).
- **LOW:** all other rows.
- Report no finding where the project's brand file or design system requires the element.
