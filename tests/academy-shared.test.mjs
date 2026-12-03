import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
test('shared workspace script parses and contains no external network calls',async()=>{const source=await readFile('src/academy-core/core.js','utf8');assert.doesNotThrow(()=>new vm.Script(source));assert.doesNotMatch(source,/\bfetch\s*\(|XMLHttpRequest|WebSocket/);assert.match(source,/learning-academy\.workspace\.v2/)});
test('shared core build assets and HTML links',async()=>{const html=await readFile('dist/index.html','utf8');assert.match(html,/data-academy-course=/);assert.match(html,/academy-core\/theme\.css/);assert.match(html,/academy-core\/core\.js/);for(const file of ['theme.css','core.js'])assert.equal(await readFile('dist/academy-core/'+file,'utf8'),await readFile('src/academy-core/'+file,'utf8'))});
