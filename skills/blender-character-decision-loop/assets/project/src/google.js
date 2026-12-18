import { DecisionError, invalid } from './errors.js';
import { isObject } from './schema.js';

export const model = 'gemini-decision-2';
export const endpoint = 'https://generativelanguage.googleapis.com/v1beta/decisions';
export const limit = 16 * 1024 * 1024;

export function keyName(env) {
  return ['GEMINI_API_KEY', 'GOOGLE_API_KEY'].find(name => env[name]?.trim()) ?? null;
}

function malformed() {
  throw new DecisionError('BAD_RESPONSE', 'Invalid or incomplete decision response.', 'Check the Decisions API contract before using any answer.');
}

const unit = p => Number.isFinite(p) && p >= 0 && p <= 1;
function sameKeys(value, keys) {
  return isObject(value) && Object.keys(value).length === keys.length && keys.every(k => Object.hasOwn(value, k));
}

function answerFor(q, a) {
  if (!isObject(a) || a.type !== q.type || !unit(a.confidence)) malformed();
  const { type, confidence, noul, choice, probabilities, score, legend } = a;
  if (type === 'noul') {
    if (!unit(noul) || Math.abs(confidence - Math.max(noul, 1 - noul)) > 0.01) malformed();
    return { type, noul, confidence };
  }
  const keys = Object.keys(q.criteria);
  if (!sameKeys(probabilities, keys)) malformed();
  const values = Object.values(probabilities);
  // The REST guide shows rounded distributions, e.g. 0.03 + 0.83 + 0.15.
  if (!values.every(unit) || Math.abs(values.reduce((s, p) => s + p, 0) - 1) > 0.02) malformed();
  if (type === 'choice') {
    if (!keys.includes(choice) || probabilities[choice] !== Math.max(...values)
        || Math.abs(confidence - probabilities[choice]) > 0.01) malformed();
    return { type, choice, probabilities, confidence };
  }
  const expected = keys.reduce((sum, k) => sum + Number(k) * probabilities[k], 0);
  if (!Number.isFinite(score) || score < 0 || score > keys.length - 1 || Math.abs(expected - score) > 0.02
      || !sameKeys(legend, keys) || !keys.every(k => legend[k] === q.criteria[k])) malformed();
  return { type, score, probabilities, legend, confidence };
}

export function decode(body, questions) {
  if (body?.prompt_feedback?.block_reason)
    throw new DecisionError('BLOCKED', 'Google blocked this input.', 'Stop and review the content policy.');
  if (!sameKeys(body?.answers, Object.keys(questions))) malformed();
  const answers = Object.fromEntries(Object.entries(questions).map(([id, q]) => [id, answerFor(q, body.answers[id])]));
  const usage = {};
  for (const name of ['total_input_tokens', 'total_output_tokens', 'total_tokens']) {
    const count = body.usage?.[name];
    if (Number.isSafeInteger(count) && count >= 0) usage[name] = count;
  }
  return { answers, usage };
}

export async function readLimited(stream) {
  const chunks = [];
  let size = 0;
  for await (const chunk of stream) {
    size += chunk.length;
    if (size > limit) invalid('Exceeded the local 16 MiB limit');
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString('utf8');
}

function httpError(status) {
  const [code, fix] = ({
    400: ['BAD_REQUEST', 'Check input size, credentials and question formats.'],
    401: ['AUTH', 'Check API credentials.'],
    403: ['PERMISSION', 'Check project, region and API access.'],
    404: ['UNAVAILABLE', 'Check model access and API version.'],
    429: ['QUOTA', 'Check quota and wait before retrying.'],
  })[status] ?? ['HTTP', 'Check Google service availability before retrying.'];
  return new DecisionError(code, 'Google returned HTTP ' + status + '.', fix);
}

export async function request(body, { env = process.env, send = fetch } = {}) {
  const source = keyName(env);
  if (!source) throw new DecisionError('NO_KEY', 'Missing API key.', 'Set GEMINI_API_KEY or GOOGLE_API_KEY in the parent process.');
  const signal = AbortSignal.timeout(30000);
  try {
    const response = await send(endpoint, {
      method: 'POST', redirect: 'error', signal, body,
      headers: { 'content-type': 'application/json', 'x-goog-api-key': env[source].trim() },
    });
    if (!response.ok) {
      await response.body?.cancel();
      throw httpError(response.status);
    }
    if (!response.body) malformed();
    return JSON.parse(await readLimited(response.body));
  } catch (error) {
    if (error instanceof DecisionError) throw error;
    if (signal.aborted || error.name === 'TimeoutError')
      throw new DecisionError('TIMEOUT', 'No complete reply in 30 seconds.', 'Check usage before resubmitting.');
    if (error instanceof SyntaxError) malformed();
    throw new DecisionError('NETWORK', 'Google request failed.', 'Check connectivity and usage before resubmitting.');
  }
}
