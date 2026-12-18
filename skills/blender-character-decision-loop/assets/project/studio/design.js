// One full-body preview per explicit request. Keep originals separate from align.py.
import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { generateImage } from './media.js';

const folder = new URL('./design/', import.meta.url);
const state = new URL('current.json', folder);
const image = id => new URL(id + '.png', folder);
const digest = data => createHash('sha256').update(data).digest('hex');
const save = record => writeFile(state, JSON.stringify(record, null, 2) + '\n');

async function current() {
  if (!existsSync(state)) return null;
  const record = JSON.parse(await readFile(state, 'utf8'));
  if (!/^[0-9a-f]{64}$/.test(record.id) || digest(await readFile(image(record.id))) !== record.id)
    throw new Error('Design image changed. Restore the exact preview before continuing.');
  return record;
}

export async function designCommand(action, args) {
  const previous = await current();
  if (action === 'approve') {
    if (!previous || args.length !== 1 || args[0] !== previous.id)
      throw new Error('Use the exact ID of the current preview after user confirmation.');
    await save({ id: previous.id, approved: true });
    console.log('Approved', previous.id);
    return;
  }
  if (args.length) throw new Error('Run the preview separately from view generation.');
  if (action === 'preview' && previous) {
    console.log(previous.approved ? 'Approved' : 'Awaiting user confirmation', image(previous.id).href);
    return;
  }
  if (action === 'revise' && (!previous || previous.approved))
    throw new Error('Revise only a pending preview. Use a new project for another approved design.');
  const config = JSON.parse(await readFile(new URL('./body/character.json', import.meta.url), 'utf8'));
  const { base, look, views, image_size, design_identity = [] } = config;
  const inputs = design_identity.map(path => new URL(path, import.meta.url));
  const { data, usage } = await generateImage([views.front, base, look].join(' '), inputs, image_size);
  const id = digest(data);
  await mkdir(folder, { recursive: true });
  if (!existsSync(image(id))) await writeFile(image(id), data, { flag: 'wx' });
  await save({ id, approved: false });
  console.log('Awaiting user confirmation', image(id).href, JSON.stringify(usage ?? {}));
}

export async function approvedDesign() {
  const record = await current();
  if (!record && !process.env.SUBJECT) {
    const head = JSON.parse(await readFile(new URL('./character.json', import.meta.url), 'utf8'));
    if (head.head_only === true) return null;
  }
  if (record?.approved !== true)
    throw new Error('Run node refs.js preview and wait for explicit user confirmation before generating views or video.');
  return image(record.id);
}
