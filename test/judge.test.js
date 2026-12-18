import test from 'node:test';
import assert from 'node:assert/strict';
import { validate } from '../skills/blender-character-decision-loop/assets/project/src/schema.js';
import { questionsFor, closeupQuestions, summarise, levels } from '../skills/blender-character-decision-loop/assets/project/studio/judge.js';
import { findMedia } from '../skills/blender-character-decision-loop/assets/project/studio/media.js';

test('judge questions are valid Decision 2 input for front and rear views', () => {
  for (const view of ['front', 'left', 'left45', 'back']) validate('decide', { input: 'x', questions: questionsFor(view) });
  assert.ok(questionsFor('front').nose);
  assert.equal(questionsFor('back').nose, undefined);
  assert.equal(questionsFor('back').nose_fix, undefined);
});

test('summary averages scores and ranks the weakest part first', () => {
  const view = (overall, ears) => ({ usage: { total_input_tokens: 10 }, answers: {
    overall: { type: 'score', score: overall }, ears: { type: 'score', score: ears },
    hair_fix: { type: 'choice', probabilities: { ok: 0.25, grooves: 0.75 } } } });
  const s = summarise({ front: view(3, 1), left: view(2, 2) });
  assert.deepEqual(s.parts, { ears: 1.5, overall: 2.5 });
  assert.equal(Object.keys(s.parts)[0], 'ears');
  assert.deepEqual(s.fixes.hair_fix, { grooves: 0.75, ok: 0.25 });
  assert.equal(s.input_tokens, 20);
  assert.equal(levels.length, 5);
});

test('media is read from model output steps only', () => {
  const part = { type: 'image', data: 'AAAA' };
  assert.equal(findMedia({ steps: [{ type: 'user_input', content: [part] }] }, 'image'), null);
  assert.equal(findMedia({ steps: [{ type: 'thought' }, { type: 'model_output', content: [{ type: 'text' }, part] }] }, 'image'), part);
  assert.equal(findMedia({}, 'video'), null);
});

test('enlarged features get their own valid questions and lead the per-view score', () => {
  for (const name of ['eye_L__front', 'nose__f033', 'mouth__left', 'ear_R__right', 'jaw__front', 'hairline__front', 'neck__back']) {
    const questions = closeupQuestions(name), part = name.match(/^[a-z]+/)[0];
    validate('decide', { input: 'x', questions });
    assert.equal(Object.keys(questions)[0], part);
    assert.ok(Object.keys(questions).every(id => /^[a-z_]+$/.test(id)), 'the API rejects dots in question ids');
  }
  const answers = { eye: { type: 'score', score: 2 }, eye_iris: { type: 'score', score: 1 } };
  assert.deepEqual(summarise({ eye_L__front: { usage: {}, answers } }).overall_by_view, { eye_L__front: 2 });
});
