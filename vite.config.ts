import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import fs from 'fs';
import path from 'path';
import {defineConfig} from 'vite';

// `vite build --mode site` (npm run build:site) builds the public site instead of the application: site.html, the home
// page without a local server (src/site), written to dist/site/ as index.html, for a static host such as Cloudflare Pages.
const SITE_OUT = 'dist/site';

export default defineConfig(({ mode }) => {
  const site = mode === 'site';
  return {
    build: site ? { outDir: SITE_OUT, emptyOutDir: true, rollupOptions: { input: path.resolve(__dirname, 'site.html') } } : undefined,
    plugins: [
      react(),
      tailwindcss(),
      // The static host serves index.html at the root: the entry page of the site is renamed.
      {
        name: 'public-site-index',
        apply: 'build',
        closeBundle(error?: Error): void {
          if (error || !site) {
            return;
          }
          const out = path.resolve(__dirname, SITE_OUT);
          fs.renameSync(path.join(out, 'site.html'), path.join(out, 'index.html'));
        },
      },
      // Copies src/assets into dist/ so root-relative URLs like
      // "/src/assets/images/..." (e.g. generate_image output) still resolve
      // in production builds. Do not remove.
      {
        name: 'copy-unbundled-src-assets',
        apply: 'build',
        closeBundle(error?: Error): void {
          if (error || site) {
            return;
          }
          const distDir = path.resolve(__dirname, 'dist');
          const srcAssets = path.resolve(__dirname, 'src/assets');
          const distAssets = path.resolve(distDir, 'src/assets');
          if (fs.existsSync(distDir) && fs.existsSync(srcAssets)) {
            fs.cpSync(srcAssets, distAssets, {recursive: true, force: true});
          }
        },
      },
    ],
    // Pre-bundle pre-installed React hook libraries at boot so lazy discovery
    // with HMR disabled cannot split React across mismatched .vite/deps hashes.
    optimizeDeps: {
      include: ['react', 'react-dom', 'react-dom/client', 'lucide-react'],
    },
    resolve: {
      dedupe: ['react', 'react-dom'],
      alias: {
        '@': path.resolve(__dirname, '.'),
      },
    },
    server: {
      // HMR is disabled in AI Studio via DISABLE_HMR env var.
      // Do not modify—file watching is disabled to prevent flickering during agent edits.
      hmr: process.env.DISABLE_HMR !== 'true',
      // Disable file watching when DISABLE_HMR is true to save CPU during agent edits.
      watch: process.env.DISABLE_HMR === 'true' ? null : {},
    },
  };
});
