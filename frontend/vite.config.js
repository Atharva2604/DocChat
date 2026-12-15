import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const BACKEND_HTTP = "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/auth": {
        target: BACKEND_HTTP,
        changeOrigin: true,
      },
      "/whoami": {
        target: BACKEND_HTTP,
        changeOrigin: true,
      },
      "/documents": {
        target: BACKEND_HTTP,
        changeOrigin: true,
      },
      "/chat": {
        target: BACKEND_HTTP,
        changeOrigin: true,
      },
      "/chats": {
        target: BACKEND_HTTP,
        changeOrigin: true,
      },
      "/health": {
        target: BACKEND_HTTP,
        changeOrigin: true,
      },
      "/ws": {
        target: BACKEND_HTTP,
        ws: true,
        changeOrigin: true,
      },
    },
  },
});
