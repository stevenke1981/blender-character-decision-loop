import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { cp, mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

test('local prompt records match returned media without storing headers or input images', async t => {
  const dir = await mkdtemp(join(tmpdir(), '角色 preview '));
  t.after(() => rm(dir, { recursive: true, force: true }));
  await cp(new URL('../skills/blender-character-decision-loop/assets/project/', import.meta.url), dir, { recursive: true });
  const studio = join(dir, 'studio');
  const fixture = join(dir, 'sample.png');
  await writeFile(fixture, 'private-image');
  process.env.GEMINI_API_KEY = 'test-only-token';
  delete process.env.GOOGLE_API_KEY;
  delete process.env.SUBJECT;
  const media = pathToFileURL(join(studio, 'media.js'));
  const { generateVideo, generateImage } = await import(media);
  let calls = 0;
  t.mock.method(globalThis, 'fetch', async (_, opts) => {
    calls++;
    const { response_format: { type } } = JSON.parse(opts.body);
    const data = Buffer.from('output-' + type).toString('base64');
    return Response.json({ steps: [{ type: 'model_output', content: [{ type, data }] }] });
  });
  const video = await generateVideo('one orbit', Array(4).fill(fixture));
  await generateImage('正面', [fixture]);
  const folder = join(studio, '.work', 'prompts');
  const files = await readdir(folder);
  assert.equal(files.length, 2);
  const raw = await Promise.all(files.map(f => readFile(join(folder, f), 'utf8')));
  for (const s of raw) {
    assert.ok(!s.includes(process.env.GEMINI_API_KEY));
    assert.ok(!s.includes(Buffer.from('private-image').toString('base64')));
  }
  const records = raw.map(s => JSON.parse(s));
  const orbit = records.find(r => r.format.type === 'video');
  assert.equal(orbit.sha256, createHash('sha256').update(video.data).digest('hex'));
  assert.equal(orbit.images, 4);
  assert.equal(orbit.prompt, 'one orbit');
  assert.equal(orbit.model, 'gemini-omni-1.2-flash');
  assert.equal(orbit.format.duration, '8s');
  assert.equal(records.find(r => r.format.type === 'image').prompt, '正面');
  await assert.rejects(generateImage('never log test-only-token'), /Secret in prompt/);
  assert.equal(calls, 2);
  assert.equal((await readdir(folder)).length, 2);
  process.env.SUBJECT = 'body';
  const body = await import(media.href + '?body');
  await writeFile(join(studio, 'body', '.work'), 'blocks the record directory');
  const result = await body.generateImage('side');
  assert.equal(result.data.toString(), 'output-image');
  assert.equal(calls, 3);
});
