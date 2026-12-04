import path from 'node:path'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': path.resolve(import.meta.dirname, './src') },
  },
  server: {
    // 開發時把 /api 轉給 FastAPI（backend/api.py，預設 8000 埠），不需要處理 CORS
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
