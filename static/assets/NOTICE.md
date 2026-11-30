# Bundled game artwork

The plugin includes six character-selection portraits and one backdrop under
`static/local-art/`. These WebP files are shipped with the UI so a clean install
does not require a separate image download or extraction step. The directory
name is retained for compatibility with existing UI resource paths.

The images were extracted from Slay the Spire 2. Game artwork belongs to Mega Crit
and its respective owners; it is not covered by this repository's source-code
license. Bundling does not imply endorsement or a separate grant of rights.
Redistribution authorization has not been independently verified here.
`static/local-art/sources.json` records the original game texture paths.

Maintainers can regenerate these assets from their local game installation with
`tools/export_ui_art.py <path-to-local-game.pck>` (requires Pillow).
The UI retains text/gradient fallbacks if an image fails to load and respects
reduced-motion settings.
