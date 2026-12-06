import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    // 3848 often hits Windows/Hyper-V excluded ranges (EACCES); 5173 is safer
    port: 5173,
    strictPort: true,
    host: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        // bus weighted OSRM solve can run a long time on large demos
        timeout: 120 * 60 * 1000,
        proxyTimeout: 120 * 60 * 1000,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
