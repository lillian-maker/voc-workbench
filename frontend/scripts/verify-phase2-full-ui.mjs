#!/usr/bin/env node
/**
 * Node entry point for Phase 2 Full-Site Playwright Hard Gate (10 Mandatory Assertions).
 * Delegates to verify_phase2_full_ui.py (Python Playwright Chromium runner) and forwards CLI flags.
 */

import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const pyScript = path.join(__dirname, 'verify_phase2_full_ui.py');

const res = spawnSync('python3', ['-u', pyScript, ...process.argv.slice(2)], {
  stdio: 'inherit',
  env: { ...process.env, NO_PROXY: '*', no_proxy: '*' },
});

process.exit(res.status ?? 1);
