import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react()],
  define: { 'import.meta.vitest': 'undefined' },
  server: { host: '127.0.0.1' },
  test: {
    environment: 'node',
    include: ['src/**/*.test.{ts,tsx}', 'tests/**/*.test.{ts,tsx}'],
    includeSource: ['src/App.tsx'],
    exclude: ['tests/**/*.spec.{ts,tsx}', 'node_modules/**', 'dist/**'],
  },
});
