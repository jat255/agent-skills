---
name: ui-restraint
description: Use when writing, styling, or reviewing anything a person sees on screen - HTML pages, artifacts, Shiny or React apps, dashboards, components, CSS, landing pages, empty states, button labels, UI copy, or CLI output meant for people. Also use when a UI looks generic, AI-generated, over-decorated, or "sloppy".
---

# UI Restraint

Every visual element and every string on a screen has one of three jobs: tell the person where they are, show the state of something, or show what they can do next. An element with none of these jobs is noise. Remove it.

Source: [LLM UI Smells](https://gist.github.com/birep/bb865b2799d3f86d55fde62d7911afbb).

## Precedence

A project's own design system wins over this skill: `_brand.yml`, a bslib theme, a brand skill such as `posit-brand`, or an existing component library. This skill then governs only what those leave open, and the motivation test below still applies inside them.

## Build to this shape

- **Palette:** neutrals with high contrast, plus one accent color that belongs to the product or domain. Use solid fills. Use a gradient only when it encodes data.
- **Type:** one family for the interface, with hierarchy from size and weight. Use monospace only for code, terminal output, identifiers, and serial numbers.
- **Structure:** separate content with whitespace, divider rules, and type scale. Use a bordered card only for an object the person can act on as a unit (select, drag, open). Make the primary workspace large; make secondary details compact. Layouts can be asymmetric.
- **Status:** show a badge only for a state that is not the default and that the person must notice (`Disconnected`, `Error`, `Syncing, 3 left`). Animate a badge only while a background process runs.
- **Motion:** animate only to show a state change or a spatial relationship (a panel opens from the button that opened it). Respect `prefers-reduced-motion`.
- **Icons:** one icon set with one stroke weight, only where the icon makes a control easier to recognize. No emoji in headings, navigation, buttons, or labels.
- **Copy:** literal nouns and verbs about the person's task. Headings name the thing (`Projects`, `Open tasks`). Button labels name the action (`Add a known value`). When a label is clear, add no sentence that explains it.

## Check every string

For each string on the screen, ask: does the person using this need it to do their task? Remove a string that describes any of these:

- The build tool, framework, or architecture (`Built with Hugo`, `Processed locally in your browser`).
- The brief or prompt that produced the UI (`One campus. One app.`, `Real services, no mocks`).
- Server or database state, in place of the person's state (`Not processed yet` becomes `We'll email you when it's ready`; a `relation: known` field becomes words the person uses).
- An instruction on a disabled control (`[Select items to import]`). Label the action and disable it.

Marketing verbs are a sign that the screen has no clear purpose: elevate, supercharge, unleash, unlock, empower, transform, seamless, intuitive, next-generation. Find out what the screen does and say that.

## Smells to search for

When reviewing, or after building, read `references/checklist.md` and check the UI against each row. The most common smells:

| Smell | Fix |
| --- | --- |
| Monospace uppercase "eyebrow" above headings (`01 // OVERVIEW`) | Delete it. The heading is enough. |
| Pulsing dot or `LIVE` / `VERIFIED` / `ACTIVE` badge on a normal, permanent state | Delete it. |
| Indigo/violet primary (`#6366f1`, `#8b5cf6`), diagonal gradients, blurred "aurora" blobs, glassmorphism | One flat accent from the domain. |
| Cards nested in cards; a grid of identical rounded bordered cards | Whitespace, rules, type hierarchy. |
| Emoji before headings or nav items | Remove, or use one icon set. |
| Cream paper background, editorial serif, terracotta or sage accents, `//` on headings | The over-correction to the purple default. Match the domain instead. |
| A hint sentence that repeats its button | Delete the hint; improve the label if needed. |

## Final test

For each flourish, ask what it tells the person. If the answer is "it looked plain without it", or that the author knew how to make it, delete it.
