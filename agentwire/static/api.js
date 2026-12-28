// The token, authorized requests, and sockets that reconnect themselves.

const KEY = 'agentwire.token';

// `agentwire portal open` hands the token over in the URL fragment, which is
// never sent to a server. Keep it, and take it out of the address bar.
const handed = new URLSearchParams(location.hash.slice(1)).get('token');
if (handed) {
  localStorage.setItem(KEY, handed);
  history.replaceState(null, '', '/');
}

function askForToken() {
  const dialog = document.getElementById('login');
  if (dialog.open) return;
  dialog.querySelector('form').onsubmit = (event) => {
    localStorage.setItem(KEY, new FormData(event.target).get('token').trim());
    location.reload();
  };
  dialog.oncancel = (event) => event.preventDefault();
  dialog.showModal();
}

const token = () => localStorage.getItem(KEY) || '';

export async function api(method, path, body) {
  const response = await fetch(path, {
    method,
    headers: { Authorization: `Bearer ${token()}` },
    body: body && JSON.stringify(body),
  });
  if (response.status === 401) askForToken();
  const text = await response.text();
  let data = {};
  try { data = JSON.parse(text); } catch { /* plain-text error */ }
  if (!response.ok) throw new Error(data.error || text || `HTTP ${response.status}`);
  return data;
}

// Open a WebSocket and keep it open. `handlers`: path() is asked again for each
// attempt; open(ws), message(event), lost(); ended() on "no such session", after
// which it stays closed. Returns a function that closes it for good.
export function connect(handlers) {
  let ws;
  let delay = 500;
  let timer;
  let closed = false;

  function attempt() {
    const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${scheme}://${location.host}${handlers.path()}`,
      ['agentwire', `agentwire.bearer.${token()}`]);
    ws.binaryType = 'arraybuffer';
    ws.onopen = () => { delay = 500; handlers.open?.(ws); };
    ws.onmessage = handlers.message;
    ws.onclose = (event) => {
      if (closed) return;
      if (event.code === 4404) { closed = true; handlers.ended?.(); return; }
      handlers.lost?.();
      // A refused upgrade does not say why; an ordinary request does.
      api('GET', '/api/projects').catch(() => {});
      timer = setTimeout(attempt, delay);
      delay = Math.min(delay * 1.6, 10000);
    };
  }

  attempt();
  return () => { closed = true; clearTimeout(timer); ws.close(); };
}
