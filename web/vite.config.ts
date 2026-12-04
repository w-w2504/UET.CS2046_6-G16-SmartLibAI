import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const webRoot = fileURLToPath(new URL('.', import.meta.url));
const sharedDataRoot = fileURLToPath(new URL('../data', import.meta.url));
// Resolve node_modules junctions so Vite can serve local package assets (such as fonts).
const nodeModulesRoot = realpathSync(fileURLToPath(new URL('./node_modules', import.meta.url)));

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    // Chỉ mở thêm thư mục dữ liệu dùng chung cho import JSONL trong demo.
    fs: { allow: [webRoot, sharedDataRoot, nodeModulesRoot] },
    proxy: {
      '/api/v1': {
        target: process.env.VITE_API_TARGET || 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
});

