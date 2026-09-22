import subprocess
from pathlib import Path


SCRIPT_PATH = Path(__file__).parents[1] / "static" / "script.js"


def test_feed_ui_handles_progress_errors_and_success() -> None:
    node_test = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[1], 'utf8');

const response = (ok, body) => ({ ok, json: async () => body });
const flush = () => new Promise(resolve => setImmediate(resolve));

function harness(outcomes) {
  const button = { disabled: false, addEventListener(_event, handler) { this.handler = handler; } };
  const status = { textContent: '', dataset: {} };
  const log = {
    children: [], firstChild: null,
    removeChild() { this.children.shift(); this.firstChild = this.children[0] || null; },
    appendChild(item) { this.children.push(item); this.firstChild = this.children[0]; },
  };
  const calls = [];
  const document = {
    getElementById(id) { return { feedButton: button, feedStatus: status, log }[id]; },
    createElement() { return { textContent: '' }; },
  };
  const fetch = url => {
    calls.push(url);
    const outcome = outcomes.shift();
    return outcome instanceof Error ? Promise.reject(outcome) : outcome;
  };
  vm.runInNewContext(source, { document, fetch, ago: () => 'now', Error });
  return { button, status, log, calls };
}

(async () => {
  let resolveFeed;
  const pendingFeed = new Promise(resolve => { resolveFeed = resolve; });
  const pending = harness([response(true, { feed_times: [] }), pendingFeed]);
  await flush();
  const pendingRequest = pending.button.handler();
  assert.equal(pending.button.disabled, true);
  assert.equal(pending.status.dataset.state, 'pending');
  pending.button.handler();
  assert.equal(pending.calls.filter(url => url === './feed').length, 1);
  resolveFeed(response(false, { detail: '급식기에 연결할 수 없습니다.' }));
  await pendingRequest;
  assert.equal(pending.button.disabled, false);
  assert.equal(pending.status.dataset.state, 'error');
  assert.match(pending.status.textContent, /연결할 수 없습니다/);
  assert.equal(pending.calls.filter(url => url === './times').length, 1);

  const network = harness([response(true, { feed_times: [] }), new Error('offline')]);
  await flush();
  await network.button.handler();
  assert.equal(network.button.disabled, false);
  assert.equal(network.status.dataset.state, 'error');
  assert.match(network.status.textContent, /서버 또는 네트워크/);
  assert.equal(network.calls.filter(url => url === './times').length, 1);

  const success = harness([
    response(true, { feed_times: [] }),
    response(true, {}),
    response(true, { feed_times: ['2024-02-15T12:00:00+00:00'] }),
  ]);
  await flush();
  await success.button.handler();
  assert.equal(success.button.disabled, false);
  assert.equal(success.status.dataset.state, 'success');
  assert.equal(success.calls.filter(url => url === './times').length, 2);
  assert.equal(success.log.children.length, 1);
})().catch(error => { console.error(error); process.exit(1); });
"""

    result = subprocess.run(
        ["node", "-e", node_test, str(SCRIPT_PATH)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
