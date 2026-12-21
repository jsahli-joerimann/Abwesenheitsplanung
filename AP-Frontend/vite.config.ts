import { defineConfig } from 'vite'
import tailwindcss from '@tailwindcss/vite'

const backendOrigin = 'http://127.0.0.1:8002'

export default defineConfig({
  plugins: [tailwindcss()],
  server: {
    host: 'localhost',
    port: 5175,
    strictPort: true,
    proxy: {
      '/api': { target: backendOrigin, changeOrigin: false },
      '/auth': { target: backendOrigin, changeOrigin: false },
    },
  },
})
