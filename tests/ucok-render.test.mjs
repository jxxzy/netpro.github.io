import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const source=await readFile(new URL('../messenger/client/features/ucok-chat.js',import.meta.url),'utf8');
const match=source.match(/function normalizeAiInline\(value\)\{[\s\S]*?\n\}/);
assert.ok(match,'normalizeAiInline must remain a standalone testable function');
const normalize=Function(`${match[0]};return normalizeAiInline;`)();

assert.equal(
  normalize('JSON: {"path":"\\\\server\\\\share", "ok": true}\\ncode: `const x = {a: 1}`'),
  'JSON: {"path":"\\\\server\\\\share", "ok": true}\\ncode: `const x = {a: 1}`',
);
assert.equal(normalize('Rumus: \\text{x_{1}} + {tetap} \\unknown\\command'), 'Rumus: x_{1} + {tetap} \\unknown\\command');
assert.equal(normalize('\\left(x+1\\right) and \\leftover'), '(x+1) and \\leftover');

assert.match(source,/const value=String\(text\?\?''\);/);
assert.match(source,/raw\.startsWith\('`'\)\?el\('code',raw\.slice\(1,-1\)\)/);
