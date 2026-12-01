import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3848,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:3847",
        changeOrigin: true,
        timeout: 300_000,
        proxyTimeout: 300_000,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
