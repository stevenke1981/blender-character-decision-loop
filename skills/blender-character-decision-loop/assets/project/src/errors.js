export class DecisionError extends Error {
  constructor(code, message, fix) {
    super(message);
    this.code = code;
    this.fix = fix;
  }
}

export function invalid(message) {
  throw new DecisionError('INVALID_INPUT', message, 'Check help and the example JSON for this command.');
}

export function failure(error) {
  const { code, message, fix } = error instanceof DecisionError
    ? error
    : new DecisionError('INTERNAL', 'Unexpected failure.', 'Check Node.js version and run doctor.');
  return { status: 'error', error: { code, message, fix } };
}
