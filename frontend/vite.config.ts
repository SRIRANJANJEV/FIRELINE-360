import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // Backend runs natively on 127.0.0.1:8000; the proxy avoids CORS in development.
      // FIRELINE_API_PROXY lets a staging/QA dev server point at a backend on another port (development only).
      // changeOrigin stays false: the API checks that a refresh request's Origin matches the Host it was sent to (CSRF defence).
      '/api': { target: process.env.FIRELINE_API_PROXY || 'http://127.0.0.1:8000', changeOrigin: false },
    },
  },
});
