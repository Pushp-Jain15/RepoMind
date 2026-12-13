import { defineConfig } from 'vite'

export default defineConfig({
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (/node_modules\/(recharts|d3-|victory-vendor)/.test(id)) return 'charts'
        },
      },
    },
  },
  server: {
    proxy: Object.fromEntries(['/api', '/analyze', '/health'].map(path => [
      path,
      'http://127.0.0.1:8765',
    ])),
  },
})
