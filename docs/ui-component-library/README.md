# Shared UI Component Reference Library

A reusable component-discovery catalog based on the user's recording of the Code & Chill components gallery.

- Source gallery: https://codeandchill.store/components
- Reference recording: `Recording 2026-11-23 204115.mp4` (36 seconds)
- Catalog: `component-catalog.json`
- Agent instructions: `SKILL.md`

## Important scope

This is a **visual and behavioural reference catalog**, not a source-code extraction. The recording shows previews and code panels but does not provide sufficiently readable source code to recreate the original implementations faithfully. No paid/proprietary source code was copied.

## How to use

1. Find a matching `id` or category in `component-catalog.json`.
2. Inspect the target app's existing framework, design tokens, components and accessibility conventions.
3. Reuse an existing implementation if possible.
4. Otherwise implement an original component following the recorded interaction pattern.
5. Use it only in the screen or feature that needs it.
6. Verify real operation states, accessibility, responsive layout and reduced-motion behaviour.

Do not add every component to every page or change the application's global theme just to use a reference component.
