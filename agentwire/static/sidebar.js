// The panel on the left: slides over the terminals, or stays beside them when pinned.

import { onOption } from './hotkeys.js';

const KEY = 'agentwire.sidebar-pinned';
const panel = document.getElementById('sidebar');
const tab = document.getElementById('sidebar-tab');
const pin = document.getElementById('sidebar-pin');

const isOpen = () => document.body.classList.contains('sidebar-open');
const isPinned = () => document.body.classList.contains('sidebar-pinned');

function setOpen(open) {
  document.body.classList.toggle('sidebar-open', open);
  panel.inert = !open;
  tab.setAttribute('aria-expanded', String(open));
}

function setPinned(pinned) {
  document.body.classList.toggle('sidebar-pinned', pinned);
  pin.setAttribute('aria-pressed', String(pinned));
  localStorage.setItem(KEY, String(pinned));
}

// Hiding a pinned panel keeps the pin, so it comes back beside the terminals.
const toggle = () => setOpen(!isOpen());

export const openSidebar = () => setOpen(true);

tab.onclick = toggle;
pin.onclick = () => setPinned(!isPinned());
onOption('Backquote', toggle);

document.addEventListener('mousedown', (event) => {
  if (isOpen() && !isPinned() && !panel.contains(event.target) && !tab.contains(event.target)) setOpen(false);
});
// Only from inside the panel: Escape in a terminal belongs to Claude.
panel.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && !isPinned()) { setOpen(false); tab.focus(); }
});

// Unpinned, it starts closed; the page opens it if there is no window to show.
setPinned(localStorage.getItem(KEY) === 'true');
setOpen(isPinned());
// Slide only from here on, not into the first picture of the page.
requestAnimationFrame(() => requestAnimationFrame(() => document.body.classList.add('ready')));
