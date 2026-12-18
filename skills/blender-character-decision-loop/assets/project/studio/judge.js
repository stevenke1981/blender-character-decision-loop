// node judge.js PAIRS_DIR OUT.json
// Asks Gemini Decision 2 how well the model (right half) matches the reference (left half) in every view.
// Whole-head pairs come from compare.py (front.png, f033.png ...), enlarged features from closeup.py (eye_L__front.png ...).
import { readFile, writeFile, readdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { run } from '../src/core.js';
import { imagePart, subject } from './media.js';

export const levels = [
  'Clearly wrong: a different shape or badly placed',
  'Recognisable but with obvious differences',
  'Similar, with moderate differences that are easy to see',
  'Close match, only small differences',
  'Practically identical',
];
const own = new URL('questions.json', subject);           // a subject other than the head brings its own questions
const custom = existsSync(own) ? JSON.parse(await readFile(own, 'utf8')) : null;
const ask = custom?.whole ?? {
  outline: 'the overall head and neck outline and proportions',
  hair_shape: 'the overall hair shape, volume, parting and hairline',
  hair_detail: 'the sculpted strand grooves and locks in the hair surface',
  eyes: 'the eyes and eyelids (opening shape, iris, lid folds)',
  brows: 'the eyebrows (shape, thickness, position)',
  nose: 'the nose (bridge, tip, wings, nostrils)',
  mouth: 'the mouth and lips',
  jaw: 'the jaw, cheeks and chin',
  ears: 'the ears (outline, size, inner folds)',
  neck: 'the neck and its cut at the bottom',
  skin: 'the skin colour and soft shading',
};
const fixes = custom?.fixes ?? {
  eyes_fix: ['What change would bring the eyes on the right closest to the left?', { ok: 'No change needed', larger: 'Make the visible eyes larger', smaller: 'Make the visible eyes smaller or less wide open', lids: 'Make the eyelid folds and upper lid line more defined', deeper: 'Set the eyes deeper under the brow' }],
  nose_fix: ['What change would bring the nose on the right closest to the left?', { ok: 'No change needed', wider: 'Make it wider', narrower: 'Make it narrower', fuller: 'Make the tip and wings rounder and better defined', longer: 'Make it longer or more projecting', shorter: 'Make it shorter or less projecting' }],
  mouth_fix: ['What change would bring the mouth on the right closest to the left?', { ok: 'No change needed', fuller: 'Make the lips fuller and softer', thinner: 'Make the lips thinner', corners: 'Raise or soften the mouth corners', lighter: 'Make the lip colour lighter and closer to the skin' }],
  jaw_fix: ['What change would bring the jaw and cheeks on the right closest to the left?', { ok: 'No change needed', wider: 'Make the lower face wider', narrower: 'Make the lower face narrower', defined: 'Define the jaw edge and cheek planes more', softer: 'Make the jaw edge softer and rounder' }],
  hair_fix: ['What change would bring the hair on the right closest to the left?', { ok: 'No change needed', grooves: 'Use fewer, broader, deeper and smoother strand grooves', volume: 'Change the volume or outline of the hair mass', warmer: 'Make the colour a lighter, warmer brown', parting: 'Make the parting or the front quiff clearer' }],
  skin_fix: ['What change would bring the skin and lighting on the right closest to the left?', { ok: 'No change needed', brighter: 'Make the skin brighter and warmer', darker: 'Make the skin darker', contrast: 'Add more soft contrast between lit and shaded areas', flatter: 'Reduce contrast between lit and shaded areas' }],
};
// Details asked about an enlarged feature. Keys match the parts in closeup.py.
const details = custom?.details ?? {
  eye: { opening: 'the shape and size of the eye opening', iris: 'the iris, pupil and highlight (size, position, colour)', lids: 'the upper lash line, the eyelid crease and the lower lid', brow: 'the eyebrow (shape, thickness, ends)', socket: 'the shading and colour around the eye' },
  nose: { bridge: 'the nose bridge and its sides', tip: 'the nose tip and underside', wings: 'the nose wings and the crease around them', nostrils: 'the nostrils (shape, size, position)', shading: 'the skin colour and shading of the nose' },
  mouth: { upper_lip: 'the upper lip outline', lower_lip: 'the lower lip outline and fullness', line: 'the line between the lips and the mouth corners', colour: 'the lip colour', around: 'the skin above and below the lips, including the groove under the nose' },
  ear: { outline: 'the ear outline and how it joins the head', rim: 'the rolled outer rim', inner: 'the inner folds and the hollow', lobe: 'the ear lobe', shading: 'the colour and shading inside the ear' },
  jaw: { chin: 'the chin shape', line: 'the jaw line and cheeks', shading: 'the shading under the lower lip and on the chin' },
  neck: { outline: 'the neck outline and how it meets the jaw and the nape', under_jaw: 'the shadow under the jaw and chin', skin: 'the neck skin colour and its change from top to bottom', cut: 'the flat cut at the bottom of the neck (shape, angle, colour)' },
  hairline: { edge: 'the edge between hair and forehead', locks: 'the hair locks above the forehead', forehead: 'the forehead shape and shading' },
};
const visible = { back: custom?.behind ?? ['outline', 'hair_shape', 'hair_detail', 'ears', 'neck', 'skin'] };
const measured = new URL('data/yaw.json', subject);
const yaw = existsSync(measured) ? JSON.parse(await readFile(measured, 'utf8')).yaw : [];
const turnedAway = view => /^back|135$/.test(view) || (view[0] === 'f' && Math.abs(yaw[+view.slice(1)] - 180) < 65);

export function questionsFor(view) {
  const parts = turnedAway(view) ? visible.back : Object.keys(ask);
  const q = { overall: { type: 'score', instructions: 'How closely does the 3D model on the right match the reference on the left, considering shape, features and colour together?', criteria: levels } };
  for (const p of parts) q[p] = { type: 'score', instructions: `Compare only ${ask[p]}. How closely does the right image match the left image?`, criteria: levels };
  for (const [id, [instructions, criteria]] of Object.entries(fixes))
    if (custom || id === 'hair_fix' || id === 'skin_fix' || !turnedAway(view)) q[id] = { type: 'choice', instructions, criteria };
  return q;
}

const closeup = /^([a-z]+?)(_[LR])?__/;
export function closeupQuestions(name) {
  const score = what => ({ type: 'score', instructions: `Compare only ${what}. How closely does the right image match the left image?`, criteria: levels });
  const part = closeup.exec(name)[1], q = { [part]: { type: 'score', instructions: 'How closely does the enlarged feature on the right match the one on the left, considering shape, position, detail and colour together?', criteria: levels } };
  for (const [id, what] of Object.entries(details[part])) q[`${part}_${id}`] = score(what);
  return q;
}

export async function judge(path, view) {
  const enlarged = closeup.test(view), questions = enlarged ? closeupQuestions(view) : questionsFor(view);
  const input = [
    { type: 'text', text: enlarged ? `The same enlarged detail of a stylised ${custom ? 'figure' : 'head'}, same crop and scale. LEFT half: the reference design. RIGHT half: a 3D model that should reproduce it. Ignore blur from enlarging. Judge the model strictly, like a character art lead.` : `Two renders of a stylised ${custom ? 'figure' : 'head'} seen from the same camera angle. LEFT half: the reference design. RIGHT half: a 3D model that should reproduce it. Judge the model strictly, like a character art lead.` },
    await imagePart(path),
  ];
  for (let attempt = 0; ; attempt++) {
    try { return await run('decide', { input, questions }); }
    catch (error) { if (attempt >= 2 || !['QUOTA', 'HTTP', 'NETWORK', 'TIMEOUT'].includes(error.code)) throw error; await new Promise(r => setTimeout(r, 4000 * (attempt + 1))); }
  }
}

const round = x => Math.round(x * 100) / 100;

export function summarise(views) {
  const scores = {}, votes = {};
  for (const { answers } of Object.values(views))
    for (const [id, a] of Object.entries(answers)) {
      if (a.type === 'score') (scores[id] ??= []).push(a.score);
      else for (const [option, p] of Object.entries(a.probabilities)) { votes[id] ??= {}; votes[id][option] = (votes[id][option] ?? 0) + p / Object.keys(views).length; }
    }
  return {
    parts: Object.fromEntries(Object.entries(scores).map(([k, v]) => [k, round(v.reduce((a, b) => a + b) / v.length)]).sort((a, b) => a[1] - b[1])),
    fixes: Object.fromEntries(Object.entries(votes).map(([k, v]) => [k, Object.fromEntries(Object.entries(v).map(([o, p]) => [o, round(p)]).sort((a, b) => b[1] - a[1]).slice(0, 3))])),
    overall_by_view: Object.fromEntries(Object.entries(views).map(([v, r]) => [v, round(Object.values(r.answers)[0].score)])),      // first question: the whole picture
    input_tokens: Object.values(views).reduce((s, r) => s + (r.usage.total_input_tokens ?? 0), 0),
  };
}

if (import.meta.filename === process.argv[1]) {
  const [dir, out] = process.argv.slice(2);
  const names = (await readdir(dir)).filter(f => /^(front|left|right|back|f)\d*\.png$/.test(f) || (closeup.test(f) && f.endsWith('.png'))).map(f => f.slice(0, -4));
  const views = {}; const queue = [...names];
  await Promise.all(Array.from({ length: 4 }, async () => {
    for (let v; (v = queue.shift());) views[v] = await judge(join(dir, v + '.png'), v);
  }));
  const summary = summarise(views);
  await writeFile(out, JSON.stringify({ summary, views: Object.fromEntries(names.map(n => [n, views[n].answers])) }, null, 1) + '\n');
  console.log(JSON.stringify(summary, null, 1));
}
