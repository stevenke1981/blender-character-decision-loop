// [SUBJECT=body] node video.js [NAME]   Writes video/<NAME>.mp4, a 360 degree orbit anchored on the reference views.
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { generateVideo, subject } from './media.js';
const here = subject;
const name = process.argv[2] ?? 'orbit';
const refs = ['front', 'left', 'back', 'right'].map(v => new URL(`refs/${v}.png`, here).pathname.replace(/^\/(\w:)/, '$1'));
const prompt = JSON.parse(await readFile(new URL('character.json', here), 'utf8')).video;
const { data, mime, usage } = await generateVideo(prompt, refs);
await mkdir(new URL('video/', here), { recursive: true });
await writeFile(new URL(`video/${name}.mp4`, here), data);
console.log(name, mime, data.length, JSON.stringify(usage ?? {}));
