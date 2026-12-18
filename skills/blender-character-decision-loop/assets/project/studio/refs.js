// [SUBJECT=body] node refs.js [view ...]   Writes refs/<view>.png. Front is made first and anchors the other views.
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { generateImage, subject } from './media.js';

const here = subject;
const file = name => new URL(`refs/${name}.png`, here);
const disk = url => url.pathname.replace(/^\/(\w:)/, '$1');
const path = name => disk(file(name));
const { base, look, views, identity = [], image_size } = JSON.parse(await readFile(new URL('character.json', here), 'utf8'));
const given = identity.map(f => disk(new URL(f, import.meta.url)));      // pictures that fix who this is, such as the finished head
const wanted = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(views);
await mkdir(new URL('refs/', here), { recursive: true });

async function make(view, anchors) {
  const same = anchors.length ? 'The attached images show the exact same character from other angles. Keep identical identity, proportions, hair shape, colors, scale and lighting. Turn only the camera. ' : '';
  const { data, usage } = await generateImage(`${same}${views[view]} ${base} ${look}`, anchors.length ? anchors.map(path) : given, image_size);
  await writeFile(file(view), data);
  console.log(view, data.length, JSON.stringify(usage ?? {}));
}

if (wanted.includes('front')) await make('front', []);
if (wanted.includes('left')) await make('left', ['front']);
const anchors = ['front', 'left'].filter(v => existsSync(file(v)));
const rest = await Promise.allSettled(wanted.filter(v => !['front', 'left'].includes(v)).map(v => make(v, anchors)));
for (const r of rest) if (r.status === 'rejected') { console.error(r.reason.message); process.exitCode = 1; }
