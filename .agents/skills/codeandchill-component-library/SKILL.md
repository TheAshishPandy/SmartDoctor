---
name: codeandchill-component-library
description: Discover and reuse UI component patterns from the user's recorded Code & Chill component collection. Use before creating upload, download, send, share, delete, favourite, search, theme-toggle, publish, payment or animated navigation controls in any of the user's applications.
---

# Shared UI Component Reference Library

Catalog path: `C:\Ashish\SharedUIComponentLibrary\component-catalog.json`

If that shared path is unavailable, look for a local copy at `docs\ui-component-library\component-catalog.json` or `.agents\skills\codeandchill-component-library\component-catalog.json`.

## Required workflow

1. Search the catalog for the feature intent/category before designing or coding a component.
2. Inspect the current application's framework, design system, typography, theme tokens, shared components and existing dependencies.
3. Prefer an existing component in that application when it already satisfies the requirement.
4. If none exists, create an original implementation inspired by the catalog's visual/behavioural description. The video is a visual reference, not a usable source-code package. Do not copy paid/proprietary source code from the gallery.
5. Do not introduce all components globally. Add a component only to the feature/screen that needs it.
6. Preserve the host application's theme, fonts, spacing, responsive rules and conventions. A reference animation must not override the application's design system.
7. Provide semantic HTML, accessible names, keyboard interaction, visible focus, responsive behaviour and reduced-motion support.
8. Use truthful states: never show uploaded/downloaded/paid/published/deleted success until the underlying operation succeeds. Include loading, success and error states where relevant.
9. Add focused unit/component tests and run relevant UI checks.
10. Keep the component reusable and documented; avoid unnecessary dependencies and duplicated implementations.

## Selection examples

- File upload: `keel-upload-button` or `upload-button-animation`
- Download/report export: `tide-download-button`, `thrum-download-animation` or `silo-download-animation`
- Message send: `dart-paper-plane-send` or `contrail-send-animation`
- Share: `splay-share-animation`
- Delete/clear: `caustic-delete-button` or `maw-delete-animation`
- Favourite/bookmark: `gild-favourite-animation`
- Light/dark mode: `lumen-theme-toggle`
- Header search: `scry-search-animation`
- Publish/deploy: `nimbus-publish-animation`
- Compact navigation: `electric-navigation-animation`
- Payment: `pay-button-animation` (only in a real payment flow)

## Source and licensing

Source gallery: https://codeandchill.store/components

The catalog records component names and visual behaviour observed in the user's video. It does not contain the original component source. Respect the source site's licensing and terms; implement original code using the host application's existing stack.
