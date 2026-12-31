function setTime(row, time) {
  const d = new Date(time);
  const year = d.getFullYear();
  const month = (d.getMonth() + 1).toString().padStart(2, "0");
  const day = d.getDate().toString().padStart(2, "0");
  const hours = d.getHours().toString().padStart(2, "0");
  const minutes = d.getMinutes().toString().padStart(2, "0");
  const seconds = d.getSeconds().toString().padStart(2, "0");
  const clock = document.createElement("strong");
  clock.textContent = `${hours}:${minutes}:${seconds}`;
  const stamp = row.firstChild;
  stamp.dateTime = time;
  stamp.textContent = "";
  stamp.append(`${year}-${month}-${day} `, clock);
}

const button = document.getElementById("feedButton");
const statusLine = document.getElementById("feedStatus");
const log = document.getElementById("log");
let logVersion = 0;

const relativeTime = new Intl.RelativeTimeFormat("en");

function elapsed(time) {
  const minutes = Math.floor((Date.now() - Date.parse(time)) / 60000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return relativeTime.format(-minutes, "minute");
  if (minutes < 1440)
    return relativeTime.format(-Math.floor(minutes / 60), "hour");
  return relativeTime.format(-Math.floor(minutes / 1440), "day");
}

function setState(row, state, label) {
  row.className = state;
  const status = document.createElement("span");
  status.textContent = label;
  row.lastChild.replaceWith(status);
}

function createRow(time) {
  const row = document.createElement("li");
  row.append(document.createElement("time"), document.createElement("span"));
  setTime(row, time);
  return row;
}

function syncHistory(times) {
  // Transient rows belong to the request, even if a history read finishes later.
  const saved = Array.from(log.children).filter((row) => row.dataset.saved);
  let index = 0;
  for (const time of times) {
    if (saved[index]?.firstChild.dateTime === time) {
      index++;
      continue;
    }
    const row = createRow(time);
    row.dataset.saved = "true";
    row.lastChild.textContent = elapsed(time);
    log.insertBefore(row, saved[index] ?? null);
  }
  for (const row of saved.slice(index)) row.remove();
}

async function updateFeedTimes() {
  const version = ++logVersion;
  try {
    const response = await fetch("./times");
    if (!response.ok) throw new Error();
    const { feed_times } = await response.json();
    if (version !== logVersion) return;
    syncHistory(feed_times);
    statusLine.textContent = "";
  } catch {
    if (version === logVersion)
      statusLine.textContent = "Could not load the feed log.";
  }
}

const feedErrors = new Map([
  ["급식기 연결 실패", "Connection failed"],
  ["급식기 작동 불가", "Feeder unavailable"],
  ["이미 급식 중", "Already feeding"],
  ["허용되지 않은 요청", "Request denied"],
  ["잘못된 요청 ID", "Invalid request ID"],
]);

function showWarning(row, detail) {
  const failure =
    feedErrors.get(detail) ??
    (/^급식 실패 \(HTTP \d{3}\)$/.test(detail) ? "Feed failed" : null);
  const unknown = !failure;
  setState(
    row,
    unknown ? "unknown" : "error",
    `⚠ ${failure ?? "Feed unconfirmed"}`,
  );
  setTimeout(
    () => {
      row.classList.add("leave");
      setTimeout(() => row.remove(), 250);
    },
    unknown ? 9000 : 4500,
  );
}

async function requestFeed() {
  if (button.disabled) return;
  button.disabled = true;
  const row = createRow(new Date().toISOString());
  row.setAttribute("role", "status");
  log.prepend(row);
  setState(row, "pending", "Feeding…");

  try {
    const response = await fetch("./feed", {
      method: "POST",
      headers: { "Idempotency-Key": crypto.randomUUID() },
      redirect: "error",
      cache: "no-store",
    });
    const body = await response.json();
    if (!response.ok) {
      showWarning(row, body?.detail);
      return;
    }
    setTime(row, body.feed_time);
    row.dataset.saved = "true";
    setState(row, "ok", "✓ Fed");
    setTimeout(() => {
      row.removeAttribute("role");
      setState(row, "", elapsed(body.feed_time));
    }, 1100);
    void updateFeedTimes();
  } catch {
    showWarning(row);
  } finally {
    button.disabled = false;
  }
}

setInterval(() => {
  for (const row of log.children) {
    if (!row.className)
      row.lastChild.textContent = elapsed(row.firstChild.dateTime);
  }
}, 15000);
void updateFeedTimes();
button.addEventListener("click", requestFeed);
