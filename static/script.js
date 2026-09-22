function dateToString(d) {
  const year = d.getFullYear();
  const month = (d.getMonth() + 1).toString().padStart(2, "0");
  const day = (d.getDate()).toString().padStart(2, "0");
  const hours = (d.getHours()).toString().padStart(2, "0");
  const minutes = (d.getMinutes()).toString().padStart(2, "0");
  return `${year}-${month}-${day} ${hours}:${minutes}`;
}



async function updateFeedTimes() {
  const response = await fetch('./times');
  if (!response.ok) {
    throw new Error('급식 기록을 불러오지 못했습니다.');
  }

  const data = await response.json();
  const list = document.getElementById("log");

  // Remove all children from the list
  while (list.firstChild) {
    list.removeChild(list.firstChild);
  }

  // Append each new time
  data.feed_times.forEach(time => {
    const item = document.createElement('li');
    const d = new Date(time);
    const timeStr = dateToString(d);
    const agoStr = ago(d.getTime());
    item.textContent = `${timeStr} (${agoStr} ago)`;
    list.appendChild(item);
  });
}

function showFeedStatus(message, state) {
  const status = document.getElementById("feedStatus");
  status.textContent = message;
  status.dataset.state = state;
}

async function getErrorMessage(response) {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") {
      return body.detail;
    }
  } catch (_) {
    // Use the generic message when an error response does not contain JSON.
  }
  return '급식 요청에 실패했습니다. 잠시 후 다시 시도하세요.';
}

async function requestFeed() {
  const button = document.getElementById("feedButton");
  if (button.disabled) {
    return;
  }

  button.disabled = true;
  showFeedStatus('급식기에 요청을 보내는 중입니다…', 'pending');

  try {
    const response = await fetch('./feed');
    if (!response.ok) {
      showFeedStatus(await getErrorMessage(response), 'error');
      return;
    }

    showFeedStatus('급식 요청을 완료했습니다.', 'success');
    try {
      await updateFeedTimes();
    } catch (_) {
      showFeedStatus('급식 요청은 완료됐지만 기록을 새로고침하지 못했습니다.', 'warning');
    }
  } catch (_) {
    showFeedStatus(
      '서버 또는 네트워크에 연결하지 못했습니다. 연결을 확인한 후 다시 시도하세요.',
      'error',
    );
  } finally {
    button.disabled = false;
  }
}

void updateFeedTimes().catch(() => {});

document.getElementById("feedButton").addEventListener("click", requestFeed);
