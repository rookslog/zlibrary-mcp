import { jest, test, expect } from '@jest/globals';
import { spawnSync } from 'node:child_process';

const runPythonBridge = jest.fn();
jest.unstable_mockModule('../lib/python-runner.js', () => ({
  runPythonBridge,
  LONG_BRIDGE_TIMEOUT_MS: 2400000,
}));
jest.unstable_mockModule('../lib/venv-manager.js', () => ({
  getManagedPythonPath: async () => '/offline/python',
}));

const { parseBridgeErrorEnvelope, callPythonFunction } = await import('../lib/python-bridge.js');
const { errorEnvelope } = await import('../lib/tool-errors.js');
const { AcquisitionTools } = await import('../lib/acquisition-tools.js');

function emitFailure(kind, failures = []) {
  // Exercise the real main exception handler; only provider dispatch is replaced.
  const child = spawnSync('.venv/bin/python', ['-c', `
import asyncio, json, os, socket, sys
from unittest.mock import AsyncMock
sys.path.insert(0, os.path.join(os.getcwd(), 'lib'))
def forbidden(*args, **kwargs):
    raise AssertionError('network forbidden')
socket.socket.connect = forbidden
socket.getaddrinfo = forbidden
from lib import python_bridge as bridge
from lib.sources.errors import AllSourcesFailedError, SourceError, SourceConfigurationError
from lib.acquisition import AcquisitionError
kind = sys.argv[1]
failures = [SourceError(**item) for item in json.loads(sys.argv[2])]
if kind == 'aggregate':
    error = AllSourcesFailedError('search', failures)
elif kind == 'single':
    error = failures[0]
elif kind == 'acquisition':
    error = AcquisitionError('output_refused', 'oversized ' * 400, occupied=True)
elif kind == 'configuration':
    error = SourceConfigurationError('oversized ' * 400, variable='PYTHON_BRIDGE_TIMEOUT')
else:
    error = ValueError('oversized ' * 400)
bridge._dispatch_bridge_function = AsyncMock(side_effect=error)
sys.argv = ['python_bridge.py', 'search_multi_source', '{"query":"book","source":"libgen"}']
asyncio.run(bridge.main())
`, kind, JSON.stringify(failures)], {
    encoding: 'utf8',
    timeout: 10000,
    env: { PATH: process.env.PATH, ZLIBRARY_PASSWORD: 'fake-password-marker' },
  });
  expect(child.error).toBeUndefined();
  expect(child.status).toBe(1);
  expect(child.stdout).toBe('');
  return child.stderr.trim().split('\n').at(-1);
}

const mirrors = [
  { provider: 'libgen', host: 'li.example.test', reason: 'dns_failure' },
  { provider: 'libgen', host: 'vg.example.test', reason: 'read_timeout' },
  { provider: 'libgen', host: 'la.example.test', reason: 'protocol_error' },
];
const longText = 'Provider title é 🌍 \\ " fake-password-marker '.repeat(100);

function longFailures(items) {
  return items.map(item => ({ ...item, detail: longText }));
}

test('long mirror failures survive Python emission and the real Node parser', () => {
  const line = emitFailure('aggregate', longFailures(mirrors));
  const parsed = parseBridgeErrorEnvelope(line);
  expect(parsed).not.toBeNull();
  expect(Buffer.byteLength(line)).toBeLessThanOrEqual(2048);
  expect(parsed.type).toBe('AllSourcesFailedError');
  expect(parsed.details).toEqual({ operation: 'search', failures: mirrors });
  expect(line).not.toContain('Provider title');
  expect(line).not.toContain('fake-password-marker');
});

test('public search reports the provider verdict instead of internal/unknown', async () => {
  const stderr = emitFailure('aggregate', longFailures(mirrors));
  runPythonBridge.mockRejectedValue(Object.assign(new Error('exit'), { exitCode: 1, stderr }));
  const tools = new AcquisitionTools(callPythonFunction, {});
  const result = await tools.call('search', { query: 'book', sources: ['libgen'] });
  expect(result.error).toMatchObject({
    code: 'provider_error', retry: 'safe', detail: { reason: 'protocol_error' },
  });
  // The shared error projection used by download retains individual mirror reasons.
  const error = await callPythonFunction('search_multi_source', {}).catch(e => e);
  const projected = errorEnvelope(error, 'search', 'libgen').error;
  expect(projected.attempts.map(({ reason }) => reason)).toEqual(mirrors.map(m => m.reason));
  expect(JSON.stringify(result) + JSON.stringify(projected)).not.toContain('Provider title');
});

test.each([true, false])('overfull aggregate preserves verdict and order (integrity=%s)', integrity => {
  const children = Array.from({ length: 40 }, (_, index) => ({
    provider: 'libgen',
    host: `mirror-${index}.example.test`,
    reason: integrity && [30, 35].includes(index) ? 'integrity_mismatch'
      : index === 39 ? 'protocol_error' : 'dns_failure',
  }));
  const line = emitFailure('aggregate', children);
  const parsed = parseBridgeErrorEnvelope(line);
  expect(parsed).not.toBeNull();
  expect(Buffer.byteLength(line)).toBeLessThanOrEqual(2048);
  const { failures, omitted_failures } = parsed.details;
  expect(omitted_failures).toBeGreaterThan(0);
  expect(failures.length + omitted_failures).toBe(children.length);
  const required = integrity ? [children[30], children[39]] : [children[39]];
  const prefix = children.filter(child => !required.includes(child))
    .slice(0, failures.length - required.length);
  expect(failures).toEqual(children.filter(child => [...prefix, ...required].includes(child)));
  const result = errorEnvelope({ context: { details: parsed.details } }, 'download', 'libgen');
  expect(result.error.code).toBe(integrity ? 'integrity_mismatch' : 'provider_error');
  expect(result.error.attempts).toHaveLength(failures.length);
  expect(JSON.stringify(result)).not.toContain('omitted_failures');
});

test('short envelope keeps its exact original bytes, including redaction', () => {
  const line = emitFailure('single', [{ ...mirrors[0], detail: 'fake-password-marker' }]);
  const message = 'libgen (li.example.test) could not be resolved (DNS returned no address) [<redacted>]';
  expect(line).toBe(
    `{"error": "${message}", "type": "SourceError", "details": {"provider": "libgen", ` +
    `"host": "li.example.test", "reason": "dns_failure", "detail": "<redacted>", ` +
    `"message": "${message}", "operation": "search"}}`
  );
});

test.each([
  ['single', 'SourceError', { ...mirrors[0], operation: 'search' }],
  ['acquisition', 'AcquisitionError', {
    reason: 'output_refused', request_issued: false, destination_occupied: true, operation: 'search',
  }],
  ['configuration', 'SourceConfigurationError', {
    reason: 'configuration_error', request_issued: false,
    variable: 'PYTHON_BRIDGE_TIMEOUT', operation: 'search',
  }],
  ['generic', 'ValueError', undefined],
])('long %s exception preserves structured evidence', (kind, type, details) => {
  const line = emitFailure(kind, longFailures([mirrors[0]]));
  const parsed = parseBridgeErrorEnvelope(line);
  expect(parsed).not.toBeNull();
  expect(Buffer.byteLength(line)).toBeLessThanOrEqual(2048);
  expect(parsed.type).toBe(type);
  expect(parsed.details).toEqual(details);
  expect(line).not.toContain('oversized');
  expect(line).not.toContain('Provider title');
});

const httpAggregate = [
  ...Array.from({ length: 3 }, (_, i) => ({
    provider: 'libgen', host: `http-${i}.example.test`, reason: 'http_error', detail: 'HTTP 503',
  })),
  ...Array.from({ length: 3 }, (_, i) => ({
    provider: 'libgen', host: `protocol-${i}.example.test`, reason: 'protocol_error',
    detail: longText,
  })),
];

async function assertProductionVerdict(stderr) {
  const environment = jest.replaceProperty(process, 'env', {
    PATH: process.env.PATH, CIRCUIT_BREAKER_THRESHOLD: '1', ZLIBRARY_SESSION_MODE: 'per-call',
  });
  try {
    // Each invocation needs a fresh breaker, not one opened by an earlier test.
    jest.resetModules();
    const { invokeAcquisitionBridge, getSearchState } = await import('../lib/zlibrary-api.js');
    expect(Buffer.byteLength(stderr)).toBeLessThanOrEqual(2048);
    runPythonBridge.mockClear();
    runPythonBridge.mockRejectedValue(Object.assign(new Error('exit'), {
      exitCode: 1, stderr, context: { details: { request_issued: true } },
    }));
    expect(getSearchState({}).libgen.breaker).toBe('closed');
    const error = await invokeAcquisitionBridge('search_multi_source', {
      query: 'book', source: 'libgen',
    }).catch(e => e);
    expect(error.context.details.request_issued).toBe(true);
    const projected = errorEnvelope(error, 'search', 'libgen').error;
    expect(projected).toMatchObject({
      code: 'provider_error', retry: 'safe', detail: { reason: 'protocol_error' },
    });
    expect(JSON.stringify(projected)).not.toContain('Provider title');
    expect(JSON.stringify(projected)).not.toContain('omitted_failures');
    expect(getSearchState({}).libgen.breaker).toBe('open');
    expect(getSearchState({}).annas.breaker).toBe('closed');
    expect(runPythonBridge).toHaveBeenCalledTimes(1);
  } finally {
    environment.restore();
  }
}

test('production acquisition bridge counts a compacted HTTP 503 aggregate', async () => {
  await assertProductionVerdict(emitFailure('aggregate', httpAggregate));
});

test('production acquisition bridge counts a compacted stderr fixture without spawning Python',
  async () => {
    // The expected projection of the oversized aggregate above lets us check
    // the production consumer independently of Python process availability.
    const failures = httpAggregate.map(({ detail, ...fields }) =>
      fields.reason === 'http_error' ? { ...fields, detail } : fields);
    const stderr = JSON.stringify({
      error: 'Bridge failure (diagnostic text omitted)',
      type: 'AllSourcesFailedError',
      details: { operation: 'search', failures },
    });
    await assertProductionVerdict(stderr);
  });

test('compacted child witnesses agree with all Node classifiers', async () => {
  const { isTransientDependencyError } = await import('../lib/retry-manager.js');
  const { isConfigurationBridgeDetail, isPermanentBridgeDetail } =
    await import('../lib/python-bridge.js');
  const reasons = [
    'aborted', 'timeout', 'auth_rejected', 'auth_backoff', 'login_failed',
    'configuration_error', 'login_state_changed', 'login_metadata_unavailable',
    'quota_exhausted', 'invalid_argument', 'output_refused', 'internal', 'breaker_open',
    'dns_failure', 'dns_timeout', 'connect_timeout', 'connect_refused', 'connect_error',
    'tls_error', 'read_timeout', 'search_timeout', 'walk_budget_exhausted',
    'mirror_slice_exhausted', 'integrity_mismatch', 'http_error', 'protocol_error',
    'partial_transfer', 'not_found', 'unknown',
  ];
  const candidates = [
    ...reasons.map(reason => ({ reason })),
    ...Array.from({ length: 500 }, (_, i) => ({
      reason: 'http_error', detail: `HTTP ${i + 100}`,
    })),
    ...['HTTP 503 extra', 'HTTP 503\n', 'HTTP ５０３', 'HTTP 099', 'HTTP 600'].map(detail => ({
      reason: 'http_error', detail,
    })),
    ...[408, 429, 500, 404, '503'].map(status_code => ({
      reason: 'http_error', status_code, detail: 'HTTP 503',
    })),
  ];
  // A false negative loses a sole transient witness; a false positive can
  // crowd out the genuine witness later in the same list.
  function aggregate(candidate, mixed, baseline) {
    const failures = Array.from({ length: 40 }, (_, i) => ({
      provider: 'libgen', host: `mirror-${i}.example.test`, reason: baseline,
    }));
    failures[36] = { ...failures[36], ...candidate };
    if (mixed) failures[37].reason = 'read_timeout';
    return { error: 'diagnostic '.repeat(200), type: 'AllSourcesFailedError', details: { failures } };
  }
  const cases = [
    ...candidates.flatMap(candidate => [false, true].map(mixed =>
      aggregate(candidate, mixed, 'protocol_error'))),
    ...reasons.map(reason => aggregate({ reason }, false, 'configuration_error')),
    ...reasons.map(reason => aggregate({ reason }, false, 'quota_exhausted')),
  ];
  // Send one batch, rather than launching a fresh Python process per status.
  const child = spawnSync('.venv/bin/python', ['-c', `
import json, sys
sys.path.insert(0, 'lib')
from python_bridge import _encode_bridge_failure
for info in json.load(sys.stdin):
    print(_encode_bridge_failure(info))
`], {
    input: JSON.stringify(cases), encoding: 'utf8', timeout: 30000, maxBuffer: 8 * 1024 * 1024,
    env: { PATH: process.env.PATH },
  });
  expect(child.error).toBeUndefined();
  expect(child.status).toBe(0);
  const lines = child.stdout.trim().split('\n');
  expect(lines).toHaveLength(cases.length);
  for (const [index, full] of cases.entries()) {
    const parsed = parseBridgeErrorEnvelope(lines[index]);
    expect(parsed).not.toBeNull();
    expect(parsed.details.omitted_failures).toBeGreaterThan(0);
    const before = { context: { details: full.details } };
    const after = { context: { details: parsed.details } };
    const verdict = value => {
      const { attempts, ...classification } = errorEnvelope(value, 'download', 'libgen').error;
      return classification;
    };
    expect({
      index, verdict: verdict(after),
      transient: isTransientDependencyError(after),
      configuration: isConfigurationBridgeDetail(parsed.details),
      permanent: isPermanentBridgeDetail(parsed.details),
    }).toEqual({
      index, verdict: verdict(before),
      transient: isTransientDependencyError(before),
      configuration: isConfigurationBridgeDetail(full.details),
      permanent: isPermanentBridgeDetail(full.details),
    });
  }
}, 40000);
