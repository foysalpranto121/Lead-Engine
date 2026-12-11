import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    port: 5173,
    proxy: {
      // LE_API_TARGET lets a second copy run against a test API, e.g. http://127.0.0.1:8100.
      "/api": { target: process.env.LE_API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: false },
    },
  },
  build: {
    chunkSizeWarningLimit: 900,
    rolldownOptions: {
      output: {
        // Libraries change less often than the app: separate files stay cached across our releases.
        codeSplitting: {
          groups: [
            // small state libraries shared by the app and the 3D office
            { name: "state", test: /node_modules[\/](zustand|use-sync-external-store)[\/]/, priority: 50 },
            { name: "react", test: /node_modules[\/](react|react-dom|scheduler)[\/]/, priority: 30 },
            { name: "ui", test: /node_modules[\/](radix-ui|@radix-ui|cmdk|sonner|lucide-react|qrcode\.react)[\/]/, priority: 20 },
            {
              name: "lib",
              test: /node_modules[\/](@tanstack|zod|react-hook-form|@hookform|i18next|i18next-browser-languagedetector|react-i18next|react-router|tailwind-merge|clsx|class-variance-authority)[\/]/,
              priority: 10,
            },
          ],
        },
      },
    },
  },
});
