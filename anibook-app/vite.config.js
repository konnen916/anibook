import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Served by the Python backend at /app/ (and loaded by Electron from there),
// so assets must be referenced under /app/.
export default defineConfig({
  base: '/app/',
  plugins: [react()],
  build: { outDir: 'dist', emptyOutDir: true },
})
