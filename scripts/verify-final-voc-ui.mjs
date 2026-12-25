#!/usr/bin/env node
/**
 * Repo-root Node entry point for Final Refactor Full-Site Playwright Hard Gate (12 Mandatory Assertions).
 * Delegates to ../frontend/scripts/verify_final_voc_ui.py and forwards CLI flags.
 */

import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const pyScript = path.join(__dirname, '..', 'frontend', 'scripts', 'verify_final_voc_ui.py');

const res = spawnSync('python3', ['-u', pyScript, ...process.argv.slice(2)], {
  stdio: 'inherit',
  env: { ...process.env, NO_PROXY: '*', no_proxy: '*' },
});

process.exit(res.status ?? 1);
