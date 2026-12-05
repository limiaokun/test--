import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      // 与 `issue-fix-bot console serve` 默认端口对齐；可用 IFB_API_PROXY 覆盖
      '/api': process.env.IFB_API_PROXY || 'http://127.0.0.1:8788',
      '/health': process.env.IFB_API_PROXY || 'http://127.0.0.1:8788',
      '/healthz': process.env.IFB_API_PROXY || 'http://127.0.0.1:8788',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
})
