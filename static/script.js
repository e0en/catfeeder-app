function dateToString(d) {
  const year = d.getFullYear();
  const month = (d.getMonth() + 1).toString().padStart(2, "0");
  const day = (d.getDate()).toString().padStart(2, "0");
  const hours = (d.getHours()).toString().padStart(2, "0");
  const minutes = (d.getMinutes()).toString().padStart(2, "0");
  return `${year}-${month}-${day} ${hours}:${minutes}`;
}

const button = document.getElementById("feedButton");
const statusLine = document.getElementById("feedStatus");
let logVersion = 0;

async function updateFeedTimes() {
  const version = ++logVersion;
  try {
    const response = await fetch('./times');
    if (!response.ok) throw new Error();
    const { feed_times } = await response.json();
    if (version !== logVersion) return;

    const items = feed_times.map(time => {
      const item = document.createElement('li');
      const d = new Date(time);
      item.textContent = `${dateToString(d)} (${ago(d.getTime())} ago)`;
      return item;
    });
    document.getElementById("log").replaceChildren(...items);
  } catch {
    if (version === logVersion && !button.disabled && !statusLine.textContent) {
      statusLine.textContent = '기록 조회 실패';
    }
  }
}

async function getErrorMessage(response) {
  const body = await response.json().catch(() => null);
  return typeof body?.detail === 'string' ? body.detail : '급식 여부 미확인';
}

async function requestFeed() {
  if (button.disabled) return;

  button.disabled = true;
  statusLine.textContent = '';
  try {
    const response = await fetch('./feed', {
      method: 'POST',
      headers: { 'Idempotency-Key': crypto.randomUUID() },
      redirect: 'error',
      cache: 'no-store',
    });
    if (!response.ok) {
      statusLine.textContent = await getErrorMessage(response);
      return;
    }
    void updateFeedTimes();
  } catch {
    statusLine.textContent = '급식 여부 미확인';
  } finally {
    button.disabled = false;
  }
}

void updateFeedTimes();
button.addEventListener("click", requestFeed);
