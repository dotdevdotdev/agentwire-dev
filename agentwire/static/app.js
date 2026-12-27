import { api, connect } from './api.js';
import { onOption } from './hotkeys.js';
import { openSidebar } from './sidebar.js';
import { TerminalPane, fontSize, saveFontSize } from './terminal.js';

const $ = (id) => document.getElementById(id);
// Open windows in their order: session name -> TerminalPane, or null until it is
// first shown (a terminal cannot be sized while it is hidden).
const panes = new Map();
let sessions = [];
let prompts = [];
let voices = {}; // session name -> 'preparing' or 'speaking'
let current = null;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function notify(error) {
  $('notice').firstElementChild.textContent = error?.message || error || '';
  $('notice').hidden = !error;
}

async function attempt(action) {
  notify('');
  try { return await action(); } catch (error) { notify(error); return null; }
}

// --- terminals ---------------------------------------------------------------

function show(name) {
  current = name;
  if (name && !panes.has(name)) panes.set(name, null);
  layout();
  if (name) panes.get(name).term.focus();
  else openSidebar();
}

function closePane(name) {
  panes.get(name)?.close();
  panes.delete(name);
  if (current === name) show([...panes.keys()].at(-1) ?? null);
  else layout();
}

function mount(name) {
  const pane = new TerminalPane($('terminals'), name, () => closePane(name));
  pane.element.addEventListener('focusin', () => { if (current !== name) show(name); });
  panes.set(name, pane);
}

function layout() {
  const grid = $('grid-toggle').ariaPressed === 'true';
  const visible = (name) => grid || name === current;
  $('terminals').classList.toggle('grid', grid);
  $('splash').hidden = panes.size > 0;
  $('bar').hidden = panes.size === 0;
  $('grid-toggle').hidden = panes.size < 2;
  $('title').textContent = current ?? '';
  document.title = current ? `${current} · AgentWire` : 'AgentWire';
  // Hide first, so that a new terminal starts at its full size.
  for (const [name, pane] of panes) if (pane) pane.element.hidden = !visible(name);
  for (const [name, pane] of panes) if (!pane && visible(name)) mount(name);
  [...panes].forEach(([name, pane], index) => {
    if (!pane) return;
    pane.element.style.order = index;
    pane.element.classList.toggle('current', name === current);
  });
  localStorage.setItem(WINDOWS_KEY, JSON.stringify({ names: [...panes.keys()], current }));
  renderOpen();
  renderSessions();
}

const WINDOWS_KEY = 'agentwire.windows';

// After a reload, open what was open without waiting for the portal's list. A
// terminal whose session has ended closes itself; `dropEnded` clears the rest.
function restoreWindows() {
  const saved = JSON.parse(localStorage.getItem(WINDOWS_KEY) ?? '{"names":[]}');
  for (const name of saved.names) panes.set(name, null);
  show(panes.has(saved.current) ? saved.current : [...panes.keys()].at(-1) ?? null);
}

function dropEnded() {
  for (const [name, pane] of [...panes]) {
    if (!pane && !sessions.some((s) => s.name === name)) closePane(name);
  }
}

// --- sidebar -----------------------------------------------------------------

function renderOpen() {
  $('open-terminals').hidden = panes.size === 0;
  $('open-list').replaceChildren(...[...panes.keys()].map((name) => {
    // Not a <button>: Safari cannot drag a row by one.
    const open = el('div', { className: 'name', role: 'button', tabIndex: 0, textContent: name, onclick: () => show(name) });
    open.onkeydown = (event) => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); show(name); }
    };
    open.ariaCurrent = String(name === current);
    const close = el('button', { type: 'button', className: 'close', textContent: '×', onclick: () => closePane(name) });
    close.title = 'Close the terminal; the session keeps running';
    close.ariaLabel = `Close the terminal of ${name}`;
    const row = el('li', { className: 'open-terminal', draggable: true }, open, close);
    row.dataset.name = name;
    return row;
  }));
}

let dragged = null;
$('open-list').ondragstart = (event) => {
  dragged = event.target.closest('.open-terminal');
  dragged.classList.add('dragging');
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/plain', dragged.dataset.name);
};
$('open-list').ondragover = (event) => {
  if (!dragged) return;
  event.preventDefault();
  const over = event.target.closest('.open-terminal');
  if (!over || over === dragged) return;
  const box = over.getBoundingClientRect();
  over[event.clientY > box.top + box.height / 2 ? 'after' : 'before'](dragged);
};
$('open-list').ondrop = (event) => event.preventDefault();
$('open-list').ondragend = () => {
  dragged = null;
  // A window may have closed or opened during the drag.
  const order = [...$('open-list').children].map((row) => row.dataset.name).filter((name) => panes.has(name));
  for (const name of order) {
    const pane = panes.get(name);
    panes.delete(name);
    panes.set(name, pane);
  }
  layout();
};

function sessionItem(session) {
  const state = voices[session.name] ?? session.status ?? 'none';
  const path = session.path.replace(/^\/Users\/[^/]+/, '~');
  const open = el('button', { type: 'button', className: 'open', onclick: () => show(session.name) },
    el('span', { className: `dot ${state}`, role: 'img', ariaLabel: state === 'none' ? 'not running Claude' : state }),
    el('span', { className: 'name', textContent: session.name }),
    el('small', { textContent: path, title: path }));
  if (session.waiting_for) open.append(el('span', { className: 'tag', textContent: `waiting: ${session.waiting_for}` }));
  open.ariaCurrent = String(session.name === current);

  // First click arms the button, the second one stops the session.
  const stop = el('button', { type: 'button', className: 'stop', textContent: '✕' });
  stop.title = 'Stop this session';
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
  const count = sessions.filter((s) => !s.service).length;
  $('count').textContent = count;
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

function showFontSize() {
  $('font-size').value = fontSize();
  $('font-size-value').textContent = `${fontSize()}px`;
}
function setFontSize(size) {
  saveFontSize(size);
  showFontSize();
  for (const pane of panes.values()) pane?.fit();
}
$('font-size').oninput = () => setFontSize($('font-size').value);
$('font-size-reset').onclick = () => setFontSize(null);
showFontSize();
window.addEventListener('resize', showFontSize); // the default follows the width

$('notice').querySelector('button').onclick = () => notify('');

const tick = () => { $('clock').textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); };
tick();
setInterval(tick, 1000);

$('close').onclick = () => closePane(current);

$('grid-toggle').onclick = () => {
  toggle($('grid-toggle'), 'aria-pressed', $('grid-toggle').ariaPressed !== 'true');
  layout();
};

function step(by) {
  if (panes.size < 2) return false;
  const names = [...panes.keys()];
  show(names[(names.indexOf(current) + by + names.length) % names.length]);
}
onOption('BracketLeft', () => step(-1));
onOption('BracketRight', () => step(1));

function connected(on) {
  $('connection').classList.toggle('online', on);
  $('connection').ariaLabel = on ? 'Connected' : 'Not connected';
  notify(on ? '' : 'Lost the portal; reconnecting…');
}

restoreWindows();
connect({
  path: () => '/ws/events',
  open: () => connected(true),
  lost: () => connected(false),
  message: (event) => {
    const update = JSON.parse(event.data);
    sessions = update.sessions ?? sessions;
    voices = update.voices ?? voices;
    if (update.prompts) { prompts = update.prompts; renderPrompts(); }
    if (update.sessions) dropEnded();
    renderSessions();
  },
});
