import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  publicDir: 'static',
  // Relative URLs let the demo build sit in any folder of a static host.
  base: mode === 'demo' ? './' : '/',
  // The demo catalog is one large JSON chunk, loaded on demand.
  build: { chunkSizeWarningLimit: 700 },
  server: { port: 3000 },
  test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'] },
}));
