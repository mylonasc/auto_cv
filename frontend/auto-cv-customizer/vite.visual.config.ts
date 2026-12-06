import { mergeConfig } from 'vite';
import base from './vite.config';

// Visual tests must never proxy writes to a normal backend on :8005.
export default mergeConfig(base, {
  server: { proxy: { '/api': { target: 'http://127.0.0.1:8019' } } },
});
