#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pyScript = path.resolve(__dirname, '../../scripts/verify_round1_home.py');
const res = spawnSync('python3', [pyScript], { stdio: 'inherit' });
process.exit(res.status ?? 1);
