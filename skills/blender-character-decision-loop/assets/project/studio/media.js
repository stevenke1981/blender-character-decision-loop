// Nano Banana 3 (images) and Omni Flash 1.2 (video) through the Interactions API.
import { readFile } from 'node:fs/promises';
import { keyName } from '../src/google.js';

const root = 'https://generativelanguage.googleapis.com/v1beta/';
export const imageModel = 'gemini-nano-banana-3';
export const videoModel = 'gemini-omni-1.2-flash';

// Every script works on one subject folder: this one (the head), or SUBJECT=body for ./body/.
export const subject = new URL(process.env.SUBJECT ? `./${process.env.SUBJECT}/` : './', import.meta.url);

function key(env = process.env) {
  const name = keyName(env);
  if (!name) throw new Error('Set GEMINI_API_KEY or GOOGLE_API_KEY.');
  return env[name].trim();
}

export async function imagePart(path) {
  const mime_type = /\.jpe?g$/i.test(path) ? 'image/jpeg' : 'image/png';
  return { type: 'image', mime_type, data: (await readFile(path)).toString('base64') };
}

export function findMedia(body, type) {
  for (const step of body.steps ?? [])
    if (step.type === 'model_output')
      for (const part of step.content ?? [])
        if (part.type === type && (part.data || part.uri)) return part;
  return null;
}

async function interact(body, seconds) {
  const response = await fetch(root + 'interactions', {
    method: 'POST', redirect: 'error', signal: AbortSignal.timeout(seconds * 1000),
    headers: { 'content-type': 'application/json', 'x-goog-api-key': key() },
    body: JSON.stringify(body),
  });
  const text = await response.text();
  if (!response.ok) throw new Error(`${body.model} HTTP ${response.status}: ${text.slice(0, 1500)}`);
  return JSON.parse(text);
}

async function bytes(part) {
  if (part.data) return Buffer.from(part.data, 'base64');
  // Only ever send the key to the Gemini Files endpoint.
  const id = /^https:\/\/generativelanguage\.googleapis\.com\/v1beta\/(files\/[\w-]+)/.exec(part.uri)?.[1];
  if (!id) throw new Error('Unexpected media URI host.');
  for (let i = 0; i < 60; i++) {
    const info = await (await fetch(root + id, { headers: { 'x-goog-api-key': key() } })).json();
    if (info.state === 'FAILED') throw new Error('Media processing failed.');
    if (info.state === 'ACTIVE') {
      const r = await fetch(`${root}${id}:download?alt=media`, { headers: { 'x-goog-api-key': key() } });
      if (!r.ok) throw new Error('Media download HTTP ' + r.status);
      return Buffer.from(await r.arrayBuffer());
    }
    await new Promise(r => setTimeout(r, 5000));
  }
  throw new Error('Media was not ready after 5 minutes.');
}

async function generate(type, body, seconds) {
  const reply = await interact(body, seconds);
  const part = findMedia(reply, type);
  if (!part) throw new Error(`${body.model} returned no ${type}: ` + JSON.stringify(reply).slice(0, 1500));
  return { data: await bytes(part), mime: part.mime_type, usage: reply.usage };
}

export async function generateImage(text, refs = [], image_size = '1K') {
  return generate('image', {
    model: imageModel,
    input: [...await Promise.all(refs.map(imagePart)), { type: 'text', text }],
    response_format: { type: 'image', mime_type: 'image/png', aspect_ratio: '1:1', image_size },
  }, 300);
}

export const orbitDuration = '8s';
export async function generateVideo(text, refs = [], { duration = orbitDuration, resolution = '720p' } = {}) {
  return generate('video', {
    model: videoModel,
    input: [...await Promise.all(refs.map(imagePart)), { type: 'text', text }],
    response_format: { type: 'video', duration, resolution, aspect_ratio: '16:9', delivery: 'uri' },
  }, 900);
}
