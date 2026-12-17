// Test-only oracle. No production imports, package installation, or npm runner.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

class OracleError extends Error {
  constructor(code) {
    super(code);
    this.code = code;
  }
}

function scalarString(value) {
  for (const character of value) {
    const code = character.codePointAt(0);
    if (code >= 0xd800 && code <= 0xdfff) throw new OracleError('surrogate');
  }
  return value;
}

function numberText(value) {
  if (!Number.isFinite(value)) throw new OracleError('nonfinite');
  if (Number.isInteger(value) && !Number.isSafeInteger(value)) {
    throw new OracleError('unsafe_integer');
  }
  // V8's builtin conversion, not a port of the Python fractional renderer.
  return JSON.stringify(value);
}

function canonical(value) {
  if (value === null) return 'null';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'number') return numberText(value);
  if (typeof value === 'string') return JSON.stringify(scalarString(value));
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (typeof value === 'object') {
    // JS sort compares UTF-16 units directly. Emit tokens, not a rebuilt object:
    // JSON.stringify(object) would reorder integer-like property names again.
    return `{${Object.keys(value).sort().map((key) =>
      `${JSON.stringify(scalarString(key))}:${canonical(value[key])}`).join(',')}}`;
  }
  throw new OracleError('unsupported');
}

function checkDecodedNames(text) {
  // JSON.parse has already checked syntax. This small independent structural
  // scan only retains object key tokens, before duplicate names can disappear.
  let cursor = 0;
  function space() {
    while (/\s/.test(text[cursor] ?? '') && cursor < text.length) cursor += 1;
  }
  function stringToken() {
    const start = cursor++;
    while (text[cursor] !== '"') {
      if (text[cursor] === '\\') cursor += 1;
      cursor += 1;
    }
    cursor += 1;
    return text.slice(start, cursor);
  }
  function value() {
    space();
    if (text[cursor] === '{') {
      cursor += 1;
      space();
      const names = new Set();
      if (text[cursor] !== '}') {
        while (true) {
          space();
          const key = JSON.parse(stringToken());
          if (names.has(key)) throw new OracleError('duplicate');
          names.add(key);
          space();
          cursor += 1; // Colon, checked by JSON.parse.
          value();
          space();
          if (text[cursor] !== ',') break;
          cursor += 1;
        }
      }
      cursor += 1;
    } else if (text[cursor] === '[') {
      cursor += 1;
      space();
      if (text[cursor] !== ']') {
        while (true) {
          value();
          space();
          if (text[cursor] !== ',') break;
          cursor += 1;
        }
      }
      cursor += 1;
    } else if (text[cursor] === '"') {
      stringToken();
    } else {
      while (cursor < text.length && !/[,\]}\s]/.test(text[cursor])) cursor += 1;
    }
  }
  value();
}

function parseCanonical(hex) {
  const raw = Buffer.from(hex, 'hex');
  if (raw.subarray(0, 3).equals(Buffer.from([0xef, 0xbb, 0xbf]))) {
    throw new OracleError('bom');
  }
  let text;
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(raw);
  } catch {
    throw new OracleError('invalid_utf8');
  }
  let parsed;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new OracleError('invalid_json');
  }
  checkDecodedNames(text);
  if (parsed === null || Array.isArray(parsed) || typeof parsed !== 'object') {
    throw new OracleError('root_object');
  }
  const encoded = Buffer.from(canonical(parsed), 'utf8');
  if (!encoded.equals(raw)) throw new OracleError('noncanonical');
  return { status: 'ok', hex: encoded.toString('hex') };
}

function digest(request) {
  for (const field of ['domain', 'media_type']) {
    const value = request[field];
    if (typeof value !== 'string' || value.length === 0 || value.includes('\0')) {
      throw new OracleError(field);
    }
    scalarString(value);
  }
  const material = Buffer.concat([
    Buffer.from('echelon-forge-authority-v1\0', 'utf8'),
    Buffer.from(request.domain, 'utf8'), Buffer.from([0]),
    Buffer.from(request.media_type, 'utf8'), Buffer.from([0]),
    Buffer.from(request.payload_hex, 'hex'),
  ]);
  return { status: 'ok', digest: createHash('sha256').update(material).digest('hex') };
}

export function evaluate(request) {
  try {
    if (request.op === 'canonical') {
      return { status: 'ok', hex: Buffer.from(canonical(request.value), 'utf8').toString('hex') };
    }
    if (request.op === 'binary64') {
      const view = new DataView(new ArrayBuffer(8));
      view.setBigUint64(0, BigInt(`0x${request.bits}`), false);
      return { status: 'ok', text: numberText(view.getFloat64(0, false)) };
    }
    if (request.op === 'parse') return parseCanonical(request.hex);
    if (request.op === 'digest') return digest(request);
    throw new OracleError('operation');
  } catch (error) {
    if (!(error instanceof OracleError)) throw error;
    return { status: 'error', code: error.code };
  }
}

// Importable by independent fixture tests; CLI protocol unchanged.
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  for (const line of readFileSync(0, 'utf8').split('\n')) {
    if (line.trim().length !== 0) process.stdout.write(`${JSON.stringify(evaluate(JSON.parse(line)))}\n`);
  }
}
