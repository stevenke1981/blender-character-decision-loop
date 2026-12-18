// [SUBJECT=body] node video.js [NAME] [--check]
import { mkdir, readFile, writeFile, unlink } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { generateVideo, subject, videoModel, orbitDuration } from './media.js';
import { approvedDesign } from './design.js';
await approvedDesign();
const args = process.argv.slice(2);
const [name = 'orbit', ...extra] = args.filter(a => a !== '--check');
if (extra.length || !/^[a-zA-Z0-9][\w-]*$/.test(name)) throw new Error('Usage: node video.js [NAME] [--check]');
const views = ['front', 'left', 'back', 'right'];
const refs = views.map(v => new URL(`refs/${v}.png`, subject));
const prompt = JSON.parse(await readFile(new URL('character.json', subject), 'utf8')).video;
if (!prompt?.trim()) throw new Error('Missing video prompt in character.json');
const hash = data => createHash('sha256').update(data).digest('hex');
const inputs = { model: videoModel, duration: orbitDuration, subject: process.env.SUBJECT || 'head', prompt: hash(prompt), views: {} };
for (const [i, ref] of refs.entries()) {
  const data = await readFile(ref);
  if (data.length < 24 || data.toString('hex', 0, 8) !== '89504e470d0a1a0a' ||
      data.readUInt32BE(16) !== data.readUInt32BE(20))
    throw new Error('Expected a square PNG. Check refs/' + views[i] + '.png and run align.py.');
  inputs.views[views[i]] = hash(data);
}
const folder = new URL('video/', subject);
const mp4 = new URL(name + '.mp4', folder);
const pending = new URL(name + '.pending.json', folder);
const receipt = new URL(name + '.json', folder);
console.log(inputs.subject, videoModel, orbitDuration, views.join(' -> '), mp4.href);
if (existsSync(mp4) || existsSync(receipt)) {
  if (!existsSync(mp4) || !existsSync(receipt)) throw new Error('Unverified existing output. Inspect before resubmitting.');
  const saved = JSON.parse(await readFile(receipt, 'utf8'));
  if (JSON.stringify(saved.inputs) !== JSON.stringify(inputs) || saved.sha256 !== hash(await readFile(mp4)))
    throw new Error('Inputs or output changed. Preserve the existing orbit and choose a new NAME.');
  console.log('Reusing verified file. Inspect frames before measuring.');
} else if (existsSync(pending)) {
  throw new Error('A request may already have been billed. Check the pending record and provider status before retrying.');
} else if (args.includes('--check')) {
  console.log('Offline input check only. No upload.');
} else {
  if (!(process.env.GEMINI_API_KEY?.trim() || process.env.GOOGLE_API_KEY?.trim())) throw new Error('Missing Gemini API key.');
  await mkdir(folder, { recursive: true });
  await writeFile(pending, JSON.stringify({ inputs, started: new Date().toISOString() }), { flag: 'wx' });
  const { data, mime, usage } = await generateVideo(prompt, refs);
  if (data.length < 12 || data.toString('ascii', 4, 8) !== 'ftyp') throw new Error('Expected MP4. Check provider status.');
  await writeFile(mp4, data, { flag: 'wx' });
  await writeFile(receipt, JSON.stringify({ inputs, sha256: hash(data), mime, usage }, null, 2), { flag: 'wx' });
  await unlink(pending);
  console.log(name, mime, data.length, 'bytes. Inspect frames before measuring.');
}
