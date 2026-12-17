// Independent test-only verification of retained Authority facts; never builds or
// admits a production authority. Only Node builtin utilities and the common
// independent identity oracle are required.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { evaluate } from './identity_oracle.mjs';

const fixtureRoot = new URL('../architecture/composition/fixtures/', import.meta.url);
const fixture = name => JSON.parse(readFileSync(new URL(name, fixtureRoot), 'utf8'));
const vectorNames = [
  'authority_resolved_composition_plan.v1.json',
  'authority_resolved_composition_plan.generation2.v1.json',
  'authority_cross_language_vector.v1.json',
  'authority_rollout_decision.v1.json',
  'authority_state_checkpoint.v1.json',
];
const vectors = vectorNames.map(fixture);
const envelopes = vectors.map(vector => JSON.parse(vector.envelope_json));
const sha = value => createHash('sha256').update(value).digest('hex');
function canonical(value) {
  const result = evaluate({ op: 'canonical', value });
  assert.equal(result.status, 'ok', result.code);
  return Buffer.from(result.hex, 'hex').toString('utf8');
}
function parseRaw(text) {
  const bytes = Buffer.from(text);
  const result = evaluate({ op: 'parse', hex: bytes.toString('hex') });
  assert.deepEqual(result, { status: 'ok', hex: bytes.toString('hex') });
}
function detachedDigest(envelope) {
  const result = evaluate({
    op: 'digest',
    domain: envelope.domain,
    media_type: envelope.media_type,
    payload_hex: Buffer.from(canonical(envelope.payload)).toString('hex'),
  });
  assert.equal(result.status, 'ok');
  return result.digest;
}

test('retained historical authority vectors have exact independent canonical bytes and bindings', () => {
  for (let i = 0; i < vectors.length; i++) {
    const vector = vectors[i];
    const envelope = envelopes[i];
    assert.equal(canonical(envelope.payload), vector.canonical_payload_bytes);
    assert.equal(canonical(envelope), vector.envelope_json);
    assert.equal(envelope.payload_sha256, vector.payload_sha256);
    assert.equal(envelope.domain, vector.domain);
    assert.equal(envelope.media_type, vector.media_type);
    assert.equal(detachedDigest(envelope), vector.payload_sha256);
    parseRaw(vector.canonical_payload_bytes);
    parseRaw(vector.envelope_json);
  }
  const [first, second, release, rollout, checkpoint] = envelopes;
  assert.equal(first.payload.writer_generation, '1');
  assert.equal(second.payload.writer_generation, '2');
  assert.equal(rollout.payload.manifest_sha256, release.payload_sha256);
  assert.equal(rollout.payload.plan_sha256, first.payload_sha256);
  assert.equal(checkpoint.payload.plan_sha256, first.payload_sha256);
  assert.equal(checkpoint.payload.release_id, release.payload.release_id);
  assert.equal(checkpoint.payload.decision_id, rollout.payload.decision_id);
});

test('the retained vector inventory is its actual release input, distinct from historical fixtures', () => {
  // Freeze the original vector generator's synthetic inventory explicitly.
  // The older stored_artifact_inventory.v1 fixture serves another qualification
  // population; it must not be silently resealed under the vector's digest.
  const inventory = JSON.parse(readFileSync(
    new URL('fixtures/authority_vector_inventory.v1.json', import.meta.url), 'utf8'));
  assert.equal(sha(canonical(inventory)), envelopes[2].payload.stored_artifact_inventory_sha256);
  const historicalInventory = fixture('stored_artifact_inventory.v1.json');
  assert.notEqual(sha(canonical(historicalInventory)), envelopes[2].payload.stored_artifact_inventory_sha256);
  const bytesByKind = [
    Buffer.from(vectors[0].envelope_json),
    Buffer.from(vectors[1].envelope_json),
    Buffer.from(vectors[4].envelope_json),
    Buffer.from('echelon-forge-generation-1-rollback-package-v1\n'),
    Buffer.from('echelon-forge-generation-2-candidate-package-v1\n'),
  ];
  assert.equal(inventory.artifacts.length, bytesByKind.length);
  for (const raw of bytesByKind) {
    const rows = inventory.artifacts.filter(row => row.blob_sha256 === sha(raw));
    assert.equal(rows.length, 1);
    assert.equal(rows[0].size, raw.length);
  }
});

// The six current plan owner inputs are admitted ASCII + safe integer values.
// Only within that verified intersection do sorted UTF-8 and UTF-16 emit the
// same byte ordering; do not conflate their general identity contracts.
function v1FixtureBytes(value) {
  const check = item => {
    if (typeof item === 'number') assert.ok(Number.isSafeInteger(item));
    if (typeof item === 'string') assert.match(item, /^[\x00-\x7f]*$/);
    if (Array.isArray(item)) item.forEach(check);
    else if (item !== null && typeof item === 'object') {
      for (const [k,v] of Object.entries(item)) { check(k); check(v); }
    }
  };
  check(value);
  return canonical(value);
}
function without(value, ...omit) {
  return Object.fromEntries(Object.entries(value).filter(([key]) => !omit.includes(key)));
}

test('actual default and reference closed-plan envelopes bind all six owner artifacts independently', () => {
  const plans = [
    fixture('default_resolved_execution_plan.v1.json'),
    JSON.parse(readFileSync(new URL('../fixtures/mechanisms/mechanism_reference_execution_plan.v1.json', import.meta.url), 'utf8')),
  ];
  for (const plan of plans) {
    const envelope = JSON.parse(plan.authority_envelope_json);
    const inputs = plan.owner_inputs;
    assert.equal(envelope.payload.authority_kind, 'resolved_execution_plan');
    assert.equal(canonical(envelope), plan.authority_envelope_json);
    assert.deepEqual(envelope.payload, plan.authority_payload_bytes);
    assert.equal(detachedDigest(envelope), envelope.payload_sha256);
    for (const [input, hashField, embeddedField] of [
      ['request', 'request_sha256', null],
      ['catalog_lock', 'catalog_lock_sha256', 'lock_sha256'],
      ['profile_projection', 'profile_projection_sha256', 'projection_sha256'],
      ['backend_request', 'backend_request_sha256', null],
      ['requested_manifest', 'requested_manifest_sha256', null],
      ['resolved_manifest', 'resolved_manifest_sha256', 'resolved_manifest_sha256'],
    ]) {
      const value = inputs[input];
      const body = embeddedField ? without(value, embeddedField, 'canonical_json') : value;
      const digest = sha(v1FixtureBytes(body));
      if (embeddedField) assert.equal(value[embeddedField], digest);
      assert.equal(plan.input_bindings[hashField], digest, input);
      assert.equal(envelope.payload[hashField], digest, input);
    }
    assert.deepEqual(envelope.payload.resolved_manifest, inputs.resolved_manifest);
    assert.deepEqual(inputs.resolved_manifest.manifest, inputs.requested_manifest);
    assert.equal(plan.plan_sha256, sha(v1FixtureBytes(without(plan, 'canonical_json', 'plan_sha256'))));
  }
});

test('receipt remains a distinct kind and domain while sharing v2 digest framing', () => {
  const receipt = fixture('run_receipt.v1.json');
  const envelope = JSON.parse(receipt.canonical_envelope_json);
  assert.equal(envelope.payload.authority_kind, 'run_receipt');
  assert.equal(envelope.domain, 'runtime.run-receipt');
  assert.equal(canonical(envelope.payload), receipt.canonical_payload_bytes);
  assert.equal(canonical(envelope), receipt.canonical_envelope_json);
  assert.equal(detachedDigest(envelope), receipt.payload_sha256);
});

test('independent raw parser rejects invalid UTF-8, BOM, surrogate, duplicate and noncanonical input', () => {
  for (const [raw, expected] of [
    [Buffer.from([0x7b, 0x22, 0x78, 0x22, 0x3a, 0xff, 0x7d]), 'invalid_utf8'],
    [Buffer.from('\ufeff{}'), 'bom'],
    [Buffer.from('{"x":"\\ud800"}'), 'surrogate'],
    [Buffer.from('{"a":1,"a":1}'), 'duplicate'],
    [Buffer.from('{"a":1,"\\u0061":1}'), 'duplicate'],
    [Buffer.from('{ "a": 1 }'), 'noncanonical'],
  ]) {
    assert.deepEqual(evaluate({ op: 'parse', hex: raw.toString('hex') }), { status: 'error', code: expected });
  }
  assert.equal(canonical({ '10': 1, '2': 2 }), '{"10":1,"2":2}');
  assert.deepEqual(evaluate({ op: 'digest', domain: '\ud800', media_type: vectors[2].media_type, payload_hex: '7b7d' }), { status: 'error', code: 'surrogate' });
  assert.deepEqual(evaluate({ op: 'canonical', value: '\ud800' }), { status: 'error', code: 'surrogate' });
});

// Preserve the historic JS release qualification negatives, not an SDK
// constructor. The normative declaration is the checked-in Authority schema;
// independent assertions also enforce canonical set and owner-specific types.
function verifyRelease(payload) {
  const schema = JSON.parse(readFileSync(new URL('../../src/runtime/contracts/authority/authority_payloads.v1.schema.json', import.meta.url), 'utf8')).$defs.release_manifest;
  assert.deepEqual(Object.keys(payload).sort(), [...schema.required].sort(), 'exact release fields');
  const nonempty = value => typeof value === 'string' && value.length > 0;
  assert.equal(payload.authority_kind, 'release_manifest', 'release owner kind');
  assert.equal(payload.writer_role, 'release_artifact_pipeline', 'release owner writer');
  assert.equal(payload.schema_version, 'echelon_forge.release_manifest.v1', 'release owner schema');
  assert.equal(payload.contract_version, 'echelon_forge.release_manifest_contract.v1', 'release owner contract');
  assert.match(payload.release_id, /^[A-Za-z][A-Za-z0-9._:-]{0,127}$/);
  for (const f of ['source_revision', 'toolchain_identity', 'rollback_deadline', 'last_reader_deadline', 'irreversible_write_boundary']) assert.ok(nonempty(payload[f]), f);
  for (const f of ['writer_generation', 'reader_generation_min', 'reader_generation_max', 'compatibility_generation', 'minimum_reader_generation', 'state_schema_generation']) assert.match(payload[f], /^(?:0|[1-9][0-9]*)$/);
  assert.ok(BigInt(payload.reader_generation_min) <= BigInt(payload.reader_generation_max), 'release reader window');
  assert.ok(['checkpoint-recovery', 'package-restart'].includes(payload.rollback_policy));
  for (const f of ['provenance_sha256', 'sbom_sha256', 'stored_artifact_inventory_sha256']) assert.match(payload[f], /^[0-9a-f]{64}$/);
  const sortedSet = values => {
    assert.ok(Array.isArray(values) && values.length > 0 && values.every(nonempty), 'non-empty set required');
    assert.deepEqual(values, [...new Set(values)].sort(), 'sorted and unique set required');
  };
  assert.ok(Array.isArray(payload.package_set));
  for (const row of payload.package_set) {
    assert.deepEqual(Object.keys(row).sort(), ['name', 'sha256']);
    assert.match(row.sha256, /^[0-9a-f]{64}$/);
  }
  sortedSet(payload.package_set.map(row => row.name));
  sortedSet(payload.supported_rows);
}

test('release qualification independently retains owner, type, reader-window and ordered-set negatives', () => {
  const release = envelopes[2];
  verifyRelease(release.payload);
  assert.equal(detachedDigest(release), vectors[2].payload_sha256);
  assert.throws(() => verifyRelease({ ...release.payload, writer_role: 'operator' }), /owner/);
  assert.throws(() => verifyRelease({ ...release.payload, supported_rows: [] }), /non-empty/);
  assert.throws(() => verifyRelease({ ...release.payload, package_set: [
    { name: 'z', sha256: 'a'.repeat(64) }, { name: 'a', sha256: 'b'.repeat(64) },
  ] }), /sorted/);
  assert.throws(() => verifyRelease({ ...release.payload, reader_generation_min: '3' }), /reader window/);
});
