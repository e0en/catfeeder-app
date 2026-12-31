import subprocess
from pathlib import Path

SCRIPT_PATH = Path(__file__).parents[1] / "static" / "script.js"


def test_feed_ui_stays_quiet_and_refreshes_logs_in_background() -> None:
    node_test = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[1], 'utf8');

const response = (ok, body) => ({ ok, json: async () => body });
const flush = () => new Promise(resolve => setImmediate(resolve));

function harness(outcomes) {
  const button = { disabled: false, addEventListener(_event, handler) { this.handler = handler; } };
  const status = { textContent: '' };
  const log = {
    children: [],
    replaceChildren(...items) { this.children = items; },
  };
  const calls = [];
  const document = {
    getElementById(id) { return { feedButton: button, feedStatus: status, log }[id]; },
    createElement() { return { textContent: '' }; },
  };
  const fetch = (url, options) => {
    if (url === './feed') {
      assert.equal(options.method, 'POST');
      assert.equal(options.redirect, 'error');
      assert.match(options.headers['Idempotency-Key'], /^[a-f0-9-]{36}$/);
    }
    calls.push(url);
    const outcome = outcomes.shift();
    return outcome instanceof Error ? Promise.reject(outcome) : outcome;
  };
  vm.runInNewContext(source, { document, fetch, crypto: require('node:crypto'), ago: () => 'now', Error });
  return { button, status, log, calls };
}

(async () => {
  let resolveFeed;
  const pendingFeed = new Promise(resolve => { resolveFeed = resolve; });
  const pending = harness([response(true, { feed_times: [] }), pendingFeed]);
  await flush();
  const pendingRequest = pending.button.handler();
  assert.equal(pending.button.disabled, true);
  assert.equal(pending.status.textContent, '');
  pending.button.handler();
  assert.equal(pending.calls.filter(url => url === './feed').length, 1);
  resolveFeed(response(false, { detail: '급식기 연결 실패' }));
  await pendingRequest;
  assert.equal(pending.button.disabled, false);
  assert.equal(pending.status.textContent, '급식기 연결 실패');
  assert.equal(pending.calls.filter(url => url === './times').length, 1);

  const network = harness([response(true, { feed_times: [] }), new Error('offline')]);
  await flush();
  await network.button.handler();
  assert.equal(network.button.disabled, false);
  assert.equal(network.status.textContent, '급식 여부 미확인');
  assert.equal(network.calls.filter(url => url === './times').length, 1);

  let resolveInitial, resolveRefresh;
  const success = harness([
    new Promise(resolve => { resolveInitial = resolve; }),
    response(true, {}),
    new Promise(resolve => { resolveRefresh = resolve; }),
  ]);
  success.status.textContent = '이전 오류';
  const request = success.button.handler();
  assert.equal(success.status.textContent, '');
  await flush();
  assert.equal(success.button.disabled, false);
  assert.equal(success.status.textContent, '');
  assert.deepEqual(success.calls, ['./times', './feed', './times']);
  resolveRefresh(response(true, { feed_times: ['2024-02-15T12:00:00+00:00'] }));
  await request;
  await flush();
  assert.equal(success.log.children.length, 1);
  resolveInitial(response(true, { feed_times: [] }));
  await flush();
  assert.equal(success.log.children.length, 1);
  assert.equal(success.status.textContent, '');

  const logError = harness([
    response(true, { feed_times: [] }), response(true, {}), new Error('offline'),
  ]);
  await flush();
  await logError.button.handler();
  await flush();
  assert.equal(logError.status.textContent, '기록 조회 실패');
  assert.equal(logError.button.disabled, false);

  const fallback = harness([
    response(true, { feed_times: [] }),
    { ok: false, json: async () => { throw new Error('not JSON'); } },
  ]);
  await flush();
  await fallback.button.handler();
  assert.equal(fallback.status.textContent, '급식 여부 미확인');
})().catch(error => { console.error(error); process.exit(1); });
"""

    result = subprocess.run(
        ["node", "-e", node_test, str(SCRIPT_PATH)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
