import { api, connect } from './api.js';
import { TerminalPane } from './terminal.js';

const $ = (id) => document.getElementById(id);
const panes = new Map(); // session name -> TerminalPane
let sessions = [];
let prompts = [];
let current = null;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function notify(error) {
  $('notice').textContent = error?.message || error || '';
  $('notice').hidden = !error;
}

async function attempt(action) {
  notify('');
  try { return await action(); } catch (error) { notify(error); return null; }
}

// --- terminals ---------------------------------------------------------------

function show(name) {
  current = name;
  if (name && !panes.has(name)) {
    panes.set(name, new TerminalPane($('terminals'), name, () => closePane(name)));
    panes.get(name).element.addEventListener('focusin', () => {
      if (current !== name) show(name);
    });
  }
  layout();
  panes.get(name)?.term.focus();
}

function closePane(name) {
  panes.get(name)?.close();
  panes.delete(name);
  if (current === name) show([...panes.keys()].at(-1) ?? null);
  else layout();
}

function layout() {
  const grid = $('grid-toggle').ariaPressed === 'true';
  $('terminals').classList.toggle('grid', grid);
  for (const [name, pane] of panes) {
    pane.element.hidden = !grid && name !== current;
    pane.element.classList.toggle('current', name === current);
  }
  $('empty').hidden = panes.size > 0;
  $('grid-toggle').hidden = panes.size < 2;
  $('title').textContent = current ?? '';
  document.title = current ? `${current} · AgentWire` : 'AgentWire';
  renderSessions();
}

// --- sidebar -----------------------------------------------------------------

function sessionItem(session) {
  const state = session.status ?? 'none';
  const says = session.waiting_for ?? session.status ?? 'not running Claude';
  const project = session.path.split('/').at(-1);
  const open = el('button', { type: 'button', className: 'open', onclick: () => show(session.name) },
    el('span', { className: `dot ${state}` }),
    el('span', { className: 'name', textContent: session.name }),
    el('small', { textContent: `${says} · ${project}` }));
  open.ariaCurrent = String(session.name === current);

  // First click arms the button, the second one stops the session.
  const stop = el('button', { type: 'button', className: 'stop', textContent: 'Stop' });
  stop.ariaLabel = `Stop ${session.name}`;
  if (stopping.has(session.name)) {
    stop.textContent = stopping.get(session.name);
    stop.className = 'stop danger';
  }
  stop.onclick = () => stopSession(session.name);
  return el('li', { className: 'session' }, open, stop);
}

const stopping = new Map(); // session name -> what its Stop button says

async function stopSession(name) {
  if (stopping.get(name) === 'Stopping…') return;
  if (!stopping.has(name)) {
    stopping.set(name, 'Sure?');
    renderSessions();
    setTimeout(() => {
      if (stopping.get(name) === 'Sure?') { stopping.delete(name); renderSessions(); }
    }, 3000);
    return;
  }
  stopping.set(name, 'Stopping…');
  renderSessions();
  await attempt(() => api('DELETE', `/api/sessions/${name.split('/').map(encodeURIComponent).join('/')}`));
  stopping.delete(name);
  renderSessions();
}

function renderSessions() {
  const focused = document.activeElement?.closest?.('.session')
    && [document.activeElement.className.split(' ')[0], document.activeElement.closest('.session').dataset.name];
  for (const [list, service] of [['sessions', false], ['service-list', true]]) {
    $(list).replaceChildren(...sessions.filter((s) => s.service === service).map((s) => {
      const item = sessionItem(s);
      item.dataset.name = s.name;
      return item;
    }));
  }
  if (focused) {
    [...document.querySelectorAll('.session')].find((li) => li.dataset.name === focused[1])
      ?.querySelector(`.${focused[0]}`)?.focus();
  }
}

// --- permission prompts --------------------------------------------------------

function describe(prompt) {
  if (typeof prompt.input.command === 'string') return prompt.input.command;
  return JSON.stringify(prompt.input, null, 2);
}

function renderPrompts() {
  $('prompts').replaceChildren(...prompts.map((prompt) => {
    const answer = (behavior) => async () => {
      await attempt(() => api('POST', `/api/permissions/${prompt.id}`, { behavior }));
    };
    return el('article', { className: 'prompt' },
      el('p', {}, el('strong', { textContent: prompt.session }), ` wants to use ${prompt.tool}`),
      el('pre', { textContent: describe(prompt) }),
      el('div', { className: 'actions' },
        el('button', { type: 'button', className: 'primary', textContent: 'Allow once', onclick: answer('allow') }),
        el('button', { type: 'button', textContent: 'Deny', onclick: answer('deny') }),
        el('button', { type: 'button', textContent: 'Open terminal', onclick: () => show(prompt.session) })));
  }));
}

// --- wiring --------------------------------------------------------------------

function toggle(button, attribute, on) {
  button.setAttribute(attribute, String(on));
}

$('new-toggle').onclick = async () => {
  const form = $('new-form');
  form.hidden = !form.hidden;
  toggle($('new-toggle'), 'aria-expanded', !form.hidden);
  if (form.hidden) return;
  form.elements.project.focus();
  const data = await attempt(() => api('GET', '/api/projects'));
  $('projects').replaceChildren(...(data?.projects ?? []).map((value) => el('option', { value })));
};

$('new-form').onsubmit = async (event) => {
  event.preventDefault();
  const form = event.target;
  const button = form.querySelector('[type=submit]');
  button.disabled = true;
  button.textContent = 'Starting…';
  const started = await attempt(() => api('POST', '/api/sessions', Object.fromEntries(new FormData(form))));
  button.disabled = false;
  button.textContent = 'Start session';
  if (!started) return;
  form.reset();
  form.hidden = true;
  toggle($('new-toggle'), 'aria-expanded', false);
  show(started.session);
};

$('sidebar-toggle').onclick = () => {
  $('sidebar').hidden = !$('sidebar').hidden;
  toggle($('sidebar-toggle'), 'aria-expanded', !$('sidebar').hidden);
};

$('grid-toggle').onclick = () => {
  toggle($('grid-toggle'), 'aria-pressed', $('grid-toggle').ariaPressed !== 'true');
  layout();
};

// Option+[ and Option+] step through the open terminals. By key code, because
// Option changes the character; in capture, so the terminal never types it.
document.addEventListener('keydown', (event) => {
  const step = { BracketLeft: -1, BracketRight: 1 }[event.code];
  if (!step || !event.altKey || event.metaKey || event.ctrlKey || panes.size < 2) return;
  event.preventDefault();
  event.stopPropagation();
  const names = [...panes.keys()];
  show(names[(names.indexOf(current) + step + names.length) % names.length]);
}, true);

connect({
  path: () => '/ws/events',
  open: () => notify(''),
  lost: () => notify('Lost the portal; reconnecting…'),
  message: (event) => {
    const update = JSON.parse(event.data);
    sessions = update.sessions ?? sessions;
    if (update.prompts) { prompts = update.prompts; renderPrompts(); }
    renderSessions();
  },
});
