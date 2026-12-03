# frontend/src/

| File | Purpose |
|---|---|
| `main.jsx` | Entry point |
| `App.jsx` | Auth, modes/dialect/output state, chat, recording, history, cursor spotlight, keyboard shortcut (`/`) |
| `Background.jsx` | Canvas network + floating SQL/pandas tokens + CSS aurora/grid layers (static when reduced-motion) |
| `SchemaStudio.jsx` | Table builder / DDL paste panel; builds the `schema_hint` sent with each request |
| `CodeBlock.jsx` | Typewriter code viewer: syntax highlight, line numbers, Copy, Download, Skip |
| `examples.js` | Click-to-try examples and rotating placeholders |
| `api.js` | API client (`/meta`, login, text, voice, history); surfaces `message` and `request_id` |
| `styles.css` | Design tokens, glass panels, animations, responsive layout |
