import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

/**
 * The dev server proxies /api to the Express gateway rather than the gateway
 * sending CORS headers.
 *
 * Two reasons. First, it needs no change to server/ at all: CORS would mean
 * adding middleware that exists purely for local development, and an
 * allow-origin list that has to be remembered and kept correct. Second, it
 * matches production. The built client is static files served from the same
 * origin as the API, so there is no cross-origin request there either -
 * proxying keeps dev and prod on the same footing, whereas CORS would make
 * dev the only environment that ever needs it.
 *
 * The browser only ever talks to the Vite origin, so there are no preflight
 * requests to get wrong.
 */
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:3001",
        changeOrigin: true,
        // A prep run takes ~150s. http-proxy would otherwise apply its own
        // socket timeouts and sever the connection mid-run, which surfaces in
        // the browser as an opaque network error rather than a real response.
        // Both sides are set: `timeout` is the incoming socket, `proxyTimeout`
        // the outgoing one to Express.
        timeout: 360_000,
        proxyTimeout: 360_000,
      },
    },
  },
  test: {
    // The default forks pool fails to spawn a worker on this Windows path
    // (it contains a space); threads starts reliably.
    pool: "threads",
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.js",
    css: false,
  },
});
