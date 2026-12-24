import assert from 'node:assert/strict';
import test from 'node:test';
import worker from './heartbeat.mjs';

test('only a successful, affirmative monitoring response sends a heartbeat', async t => {
  const env = {HEARTBEAT_URL: 'https://hc-ping.com/test'};
  for (const [result, path] of [
    [Response.json({ok: true}), '/test'],
    [Response.json({ok: false}), '/test/fail'],
    [Response.json({ok: 'true'}), '/test/fail'],
    [Response.json({ok: true}, {status: 503}), '/test/fail'],
    [Response.redirect('https://example.com'), '/test/fail'],
    [new Response('not json'), '/test/fail'],
    [new DOMException('timeout', 'TimeoutError'), '/test/fail'],
  ]) {
    const calls = [];
    t.mock.method(globalThis, 'fetch', async (url, options) => {
      calls.push([String(url), options.redirect, options.signal instanceof AbortSignal]);
      if (calls.length > 1) return new Response();
      if (result instanceof Error) throw result;
      return result;
    });
    await worker.scheduled(null, env);
    t.mock.restoreAll();
    assert.deepEqual(calls, [
      ['https://health.malice.biz/monitoring', 'manual', true],
      ['https://hc-ping.com' + path, 'manual', true],
    ]);
  }
  t.mock.method(globalThis, 'fetch', async () => { throw new Error(env.HEARTBEAT_URL); });
  await assert.rejects(worker.scheduled(null, env), {message: 'Healthchecks delivery failed'});
});
