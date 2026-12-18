// [SUBJECT=body] node refs.js [view ...]   Writes refs/<view>.png. Front is made first and anchors the other views.
import { copyFile, mkdir, readFile, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { generateImage, subject } from './media.js';
import { approvedDesign, designCommand } from './design.js';

const [action, ...args] = process.argv.slice(2);
if (['preview', 'revise', 'approve'].includes(action)) {
  await designCommand(action, args);
  process.exit(0);
}
const design = await approvedDesign();
const body = process.env.SUBJECT === 'body';

const here = subject;
const file = name => new URL(`refs/${name}.png`, here);
const { base, look, views, identity = [], image_size } = JSON.parse(await readFile(new URL('character.json', here), 'utf8'));
const given = identity.map(f => new URL(f, import.meta.url));
// Default to resuming a partial generation. Explicit names request a redraw.
const wanted = action ? [action, ...args] : Object.keys(views).filter(v => !existsSync(file(v)));
if (wanted.some(v => !Object.hasOwn(views, v))) throw new Error('Unknown reference view.');
await mkdir(new URL('refs/', here), { recursive: true });

async function make(view, anchors) {
  const same = anchors.length ? 'The attached images show the exact same character from other angles. Keep identical identity, proportions, hair shape, colors, scale and lighting. Turn only the camera. ' : '';
  const portrait = !body && design && view === 'front';
  const instruction = portrait ? 'Use the approved full-body design for facial identity, hair, colors and accessories. Frame the head and neck only. ' : same;
  const inputs = anchors.map(file);
  if (portrait) inputs.push(design);
  if (body || !anchors.length) inputs.push(...given);
  const { data, usage } = await generateImage(`${instruction}${views[view]} ${base} ${look}`, inputs, image_size);
  await writeFile(file(view), data);
  console.log(view, data.length, JSON.stringify(usage ?? {}));
}

if (body) {
  if (!existsSync(file('front'))) await copyFile(design, file('front'));
} else if (wanted.includes('front')) await make('front', []);
if (wanted.includes('left')) await make('left', ['front']);
const anchors = ['front', 'left'].filter(v => existsSync(file(v)));
const rest = await Promise.allSettled(wanted.filter(v => !['front', 'left'].includes(v)).map(v => make(v, anchors)));
for (const r of rest) if (r.status === 'rejected') { console.error(r.reason.message); process.exitCode = 1; }
