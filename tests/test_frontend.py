import subprocess
from pathlib import Path

SCRIPT_PATH = Path(__file__).parents[1] / "static" / "script.js"


def test_feed_log_transitions_and_background_refresh() -> None:
    node_test = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[1], 'utf8');

const response = (ok, body) => ({ ok, json: async () => body });
const flush = () => new Promise(resolve => setImmediate(resolve));

function harness(outcomes) {
  const button = { textContent: 'Feed', disabled: false, addEventListener(_event, handler) { this.handler = handler; } };
  const status = { textContent: '' };
  const log = {
    children: [],
    prepend(row) { this.children.unshift(row); },
    insertBefore(row, next) {
      const index = next ? this.children.indexOf(next) : this.children.length;
      this.children.splice(index, 0, row);
    },
  };
  const calls = [];
  const document = {
    getElementById(id) { return { feedButton: button, feedStatus: status, log }[id]; },
    createElement() {
      const row = {
        dataset: {},
        append(time, label) {
          this.firstChild = time;
          this.lastChild = label;
          label.replaceWith = next => {
            next.replaceWith = label.replaceWith;
            row.lastChild = next;
          };
        },
        setAttribute() {},
        removeAttribute() {},
        classList: { add(name) { row.className += ' ' + name; } },
        remove() { log.children = log.children.filter(item => item !== row); },
      };
      return row;
    },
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
  const timers = new Map();
  const setTimeout = (fn, delay) => timers.set(delay, fn);
  vm.runInNewContext(source, {
    document, fetch, crypto: require('node:crypto'), setTimeout, setInterval() {},
  });
  return { button, status, log, calls, run: delay => timers.get(delay)() };
}

(async () => {
  let resolveFeed;
  const pendingFeed = new Promise(resolve => { resolveFeed = resolve; });
  const pending = harness([response(true, { feed_times: [] }), pendingFeed]);
  await flush();
  const pendingRequest = pending.button.handler();
  assert.equal(pending.button.disabled, true);
  assert.equal(pending.button.textContent, "Feed");
  assert.equal(pending.status.textContent, '');
  const failedRow = pending.log.children[0];
  assert.equal(failedRow.className, 'pending');
  assert.equal(failedRow.lastChild.textContent, 'Feeding…');
  pending.button.handler();
  assert.equal(pending.calls.filter(url => url === './feed').length, 1);
  resolveFeed(response(false, { detail: '급식기 연결 실패' }));
  await pendingRequest;
  assert.equal(pending.button.disabled, false);
  assert.equal(pending.button.textContent, "Feed");
  assert.equal(failedRow.lastChild.textContent, '⚠ Connection failed');
  pending.run(4500);
  assert.match(failedRow.className, /leave/);
  pending.run(250);
  assert.equal(pending.log.children.length, 0);
  assert.equal(pending.calls.filter(url => url === './times').length, 1);

  const network = harness([response(true, { feed_times: [] }), new Error('offline')]);
  await flush();
  await network.button.handler();
  assert.equal(network.button.disabled, false);
  assert.equal(network.log.children[0].className, 'unknown');
  network.run(9000);
  network.run(250);
  assert.equal(network.log.children.length, 0);
  assert.equal(network.calls.filter(url => url === './times').length, 1);

  const feed_time = new Date().toISOString();
  let resolveInitial, resolveRefresh;
  const success = harness([
    new Promise(resolve => { resolveInitial = resolve; }),
    response(true, { feed_time }),
    new Promise(resolve => { resolveRefresh = resolve; }),
  ]);
  const request = success.button.handler();
  const row = success.log.children[0];
  await flush();
  assert.equal(success.button.disabled, false);
  assert.equal(success.status.textContent, '');
  assert.deepEqual(success.calls, ['./times', './feed', './times']);
  resolveRefresh(response(true, { feed_times: [feed_time, '2024-02-15T12:00:00+00:00'] }));
  await request;
  await flush();
  assert.equal(success.log.children.length, 2);
  assert.equal(success.log.children[0], row);
  assert.equal(row.firstChild.dateTime, feed_time);
  assert.match(row.firstChild.lastChild.textContent, /^\d{2}:\d{2}:\d{2}$/);
  assert.match(success.log.children[1].firstChild.lastChild.textContent, /:00$/);
  assert.equal(row.lastChild.textContent, '✓ Fed');
  success.run(1100);
  assert.equal(row.lastChild.textContent, 'Just now');
  resolveInitial(response(true, { feed_times: [] }));
  await flush();
  assert.equal(success.log.children.length, 2);
  assert.equal(success.status.textContent, '');

  const logError = harness([
    response(true, { feed_times: [] }), response(true, { feed_time }), new Error('offline'),
  ]);
  await flush();
  await logError.button.handler();
  await flush();
  assert.equal(logError.status.textContent, 'Could not load the feed log.');
  assert.equal(logError.button.disabled, false);
  assert.equal(logError.log.children[0].className, 'ok');

  const fallback = harness([
    response(true, { feed_times: [] }),
    { ok: false, json: async () => { throw new Error('not JSON'); } },
  ]);
  await flush();
  await fallback.button.handler();
  assert.equal(fallback.log.children[0].lastChild.textContent, '⚠ Feed unconfirmed');
})().catch(error => { console.error(error); process.exit(1); });
"""

    result = subprocess.run(
        ["node", "-e", node_test, str(SCRIPT_PATH)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
