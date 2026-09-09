# CrackedIt client

React frontend for the CrackedIt prep-report flow.

Requires the Express gateway on port 3001 and the FastAPI service on port
8000. `/api` is proxied to the gateway by the dev server (see
`vite.config.js`), so no CORS configuration is needed.

```bash
npm install
npm run dev     # http://localhost:5173
npm test        # 20 tests, no backend or API keys required
npm run build
```
