# frontend/ - React chat UI

**Feature:** React 18 + Vite single-page app (not Streamlit) with an animated data-constellation background, glass UI, and:
- **General / Connected DB** mode switch, **SQL / Python / Auto** output and **dialect** picker
- **Schema Studio**: describe your own tables (builder or pasted DDL), saved in the browser
- Click-to-try examples, typewriter code output with line numbers, copy / download, Edit & retry
- Mic recording with live waveform, audio upload, history sidebar, clear error and "invalid question" states
- Banner when the mock LLM is active; honours `prefers-reduced-motion`

| Path | Purpose |
|---|---|
| `src/` | UI code (see `src/README.md`) |
| `Dockerfile` | Multi-stage: node build -> nginx static serve |
| `nginx.conf` | Serves the SPA, proxies `/api` and `/health` to `backend:8000`, security headers |
| `vite.config.js` | Dev proxy to `localhost:8000` |

## Docker
```bash
docker build -t qc-frontend frontend
```
Expects a host named `backend` (provided by compose).

## Local dev
```bash
npm ci && npm run dev      # http://localhost:5173, backend on :8000
npm run build              # production bundle in dist/
```
Token is kept in `sessionStorage`; see the security checklist for the trade-off.
