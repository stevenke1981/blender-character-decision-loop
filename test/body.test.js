import test from 'node:test';
import assert from 'node:assert/strict';
import { validate } from '../skills/blender-character-decision-loop/assets/project/src/schema.js';

test('a body brings its own questions and looks for nothing it cannot see from behind', async () => {
  process.env.SUBJECT = 'body';
  const body = await import('../skills/blender-character-decision-loop/assets/project/studio/judge.js');
  for (const view of ['front0', 'left45', 'back180']) validate('decide', { input: 'x', questions: body.questionsFor(view) });
  assert.ok(body.questionsFor('front0').trousers);
  assert.equal(body.questionsFor('front0').nose, undefined);
  validate('decide', { input: 'x', questions: body.closeupQuestions('hand_L__left') });
});
