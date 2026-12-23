import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const projectRoot = path.resolve(__dirname, '..');

const FORBIDDEN_TERMS = [
  '内部编号',
  '价值流',
  'BVS',
  'SCN',
  'MCP',
  '哨兵',
  '钉住',
  '证据',
  '置信度',
  '配额',
  'SSOT',
  'DIH',
  'AGT-',
  'VOC',
  'Momcozy',
  'slot 0',
  'D01_OWN_BS03',
  '【待确认】',
  'B6（T2）',
];

const FORBIDDEN_REGEXES = [
  { label: '内部数据集代号 (D01–D34)', regex: /[（(]D(?:0[1-9]|[12]\d|3[0-4])[）)]/ },
  { label: '内部枚举表名 MONITORED_PRODUCTS', regex: /\bMONITORED_PRODUCTS\b/ },
];

function collectFiles(targetPath) {
  const results = [];
  if (!fs.existsSync(targetPath)) return results;
  const stat = fs.statSync(targetPath);
  if (stat.isFile()) {
    results.push(targetPath);
    return results;
  }
  for (const entry of fs.readdirSync(targetPath)) {
    results.push(...collectFiles(path.join(targetPath, entry)));
  }
  return results;
}

const filesToScan = [
  path.join(projectRoot, 'index.html'),
  ...collectFiles(path.join(projectRoot, 'src')),
];

const hits = [];

for (const file of filesToScan) {
  const content = fs.readFileSync(file, 'utf8');
  const lines = content.split(/\r?\n/);
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    for (const term of FORBIDDEN_TERMS) {
      const regex = new RegExp(term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i');
      if (regex.test(line)) {
        hits.push({
          file: path.relative(projectRoot, file),
          line: i + 1,
          term,
          excerpt: line.trim(),
        });
      }
    }
    for (const { label, regex } of FORBIDDEN_REGEXES) {
      if (regex.test(line)) {
        hits.push({
          file: path.relative(projectRoot, file),
          line: i + 1,
          term: label,
          excerpt: line.trim(),
        });
      }
    }
  }
}

console.log(`Scanned ${filesToScan.length} files (index.html + src/**) for ${FORBIDDEN_TERMS.length} forbidden terms.`);
if (hits.length > 0) {
  console.error(`FAILED: Found ${hits.length} forbidden word hit(s):`);
  for (const hit of hits) {
    console.error(`  - ${hit.file}:${hit.line} matched "${hit.term}" -> ${hit.excerpt}`);
  }
  process.exit(1);
}

console.log('PASSED: 0 forbidden word hits.');
