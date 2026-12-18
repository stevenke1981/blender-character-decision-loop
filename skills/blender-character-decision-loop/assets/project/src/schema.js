import { invalid } from './errors.js';

const text = { type: 'string', minLength: 1, pattern: '\\S' };
const flag = description => ({ type: 'boolean', description });
const literal = value => ({ type: 'string', enum: [value] });
const object = (properties, required = Object.keys(properties)) => ({
  type: 'object', properties, required, additionalProperties: false,
});
const map = (schema, minProperties, maxProperties) => ({
  type: 'object', additionalProperties: schema, minProperties, maxProperties,
  propertyNames: { ...text, pattern: '^(?!\\s)(?!.*[\\x00-\\x1F\\x7F-\\x9F]).*\\S$' },
});

const options = map(text, 2, 255);
const candidates = { ...map(text, 2, 254), description: 'Map 2–254 IDs to descriptions. The ID none is reserved.' };
const levels = { type: 'array', minItems: 2, maxItems: 255, items: text };
const binary = object({ true_description: text, false_description: text }, []);
const question = (type, criteria) => object({
  type: literal(type), instructions: text, criteria,
}, type === 'noul' ? ['type', 'instructions'] : ['type', 'instructions', 'criteria']);
const questions = map({ anyOf: [
  question('noul', binary), question('choice', options), question('score', levels),
] }, 1, 1000);

const media = ['image', 'audio', 'video', 'document'].map(type => object({
  type: literal(type),
  mime_type: type === 'document' ? literal('application/pdf')
    : { type: 'string', pattern: '^' + type + '/[a-zA-Z0-9.+_-]+$' },
  data: { type: 'string', minLength: 4, pattern: '^[A-Za-z0-9+/]+={0,2}$' },
}));
const input = { anyOf: [text, {
  type: 'array', minItems: 1, items: { anyOf: [object({ type: literal('text'), text }), ...media] },
}] };
const live = { ...flag('Default true. Send to Google (may incur charges). Set false for preview.'), default: true };
const spec = (description, properties = {}, required = []) => ({
  description, inputSchema: object(properties, required),
});
const single = (description, criteria, optional = false) => spec(description,
  { input, instructions: text, criteria, live },
  optional ? ['input', 'instructions'] : ['input', 'instructions', 'criteria']);
const selection = description => spec(description, { task: text, candidates, live }, ['task', 'candidates']);

export const commands = {
  decide: spec('Evaluate 1–1000 independent questions on shared input.', { input, questions, live }, ['input', 'questions']),
  noul: single('Estimate P(yes) for one question.', binary, true),
  choice: single('Choose one option from an ID-to-description map.', options),
  score: single('Rate against ordered descriptions starting at level 0.', levels),
  route: selection('Recommend one available agent or model for a task. Advisory only.'),
  skills: selection('Recommend one skill from supplied descriptions. No disk access.'),
  locate: spec('Ask Gemini for an element ID. Never interacts with the desktop.',
    { target: text, candidates, live }, ['target', 'candidates']),
  doctor: spec('Check runtime and key presence offline. Live sends a fixed test only.',
    { live: { ...flag('Send a billable test. Default false.'), default: false } }),
  help: spec('List commands, examples and offline/live behavior.'),
};

export const tools = Object.entries(commands).map(([name, spec]) => ({
  name: 'gd2_' + name, ...spec,
}));

export const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);

// Only the schema keywords used above. Keep CLI and MCP validation identical.
function mismatch(schema, value, path) {
  if (schema.anyOf) {
    const branch = schema.anyOf.find(s => s.properties?.type.enum.includes(value?.type));
    if (branch) return mismatch(branch, value, path);
    if (schema.anyOf.some(s => !mismatch(s, value, path))) return;
    return path + ' has an unsupported type or shape';
  }
  if (schema.type === 'array') {
    if (!Array.isArray(value) || value.length < schema.minItems || value.length > schema.maxItems)
      return path + ' must be an array of ' + schema.minItems + ' or more items (max ' + (schema.maxItems ?? 'unbounded') + ')';
    for (const [i, item] of value.entries()) {
      const issue = mismatch(schema.items, item, path + '[' + i + ']');
      if (issue) return issue;
    }
    return;
  }
  if (schema.type === 'object') {
    if (!isObject(value)) return path + ' must be an object';
    const keys = Object.keys(value);
    if (keys.length < schema.minProperties || keys.length > schema.maxProperties)
      return path + ' requires ' + schema.minProperties + '–' + schema.maxProperties + ' entries';
    for (const key of schema.required ?? [])
      if (!Object.hasOwn(value, key)) return path + '.' + key + ' is required';
    for (const [index, key] of keys.entries()) {
      if (schema.propertyNames && mismatch(schema.propertyNames, key, path))
        return path + ' needs nonempty IDs without outer whitespace or controls';
      const known = Object.hasOwn(schema.properties ?? {}, key);
      const child = known ? schema.properties[key] : schema.additionalProperties;
      if (!child) return path + ' has an unknown field';
      const issue = mismatch(child, value[key], known ? path + '.' + key : path + '[' + index + ']');
      if (issue) return issue;
    }
    return;
  }
  if (typeof value !== schema.type || (schema.enum && !schema.enum.includes(value))
    || value.length < schema.minLength || (schema.pattern && !new RegExp(schema.pattern).test(value)))
    return path + ' is not a valid ' + schema.type;
}

export function validate(name, args) {
  if (!Object.hasOwn(commands, name)) invalid('Unknown command');
  const issue = mismatch(commands[name].inputSchema, args, name);
  if (issue) invalid(issue);
  if (Array.isArray(args.input)) {
    for (const part of args.input) {
      if (part.data && Buffer.from(part.data, 'base64').toString('base64') !== part.data)
        invalid('Use padded standard base64 for media data');
    }
  }
}
