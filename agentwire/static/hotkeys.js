// Option shortcuts. They match the physical key, because Option changes the
// character, and run in capture on window, so a terminal never types them.

// Option+` is also how macOS starts an accent. In Safari the accent can be in the
// focused field before its keydown arrives, so remember the field when Option goes
// down. Or macOS holds it and puts it on the next letter: "`l", or "à".
const ACCENTS = ['`', '´', '¨', 'ˆ', '˜', '^', '~'];
let before = null;
let mayBeHeld = false;

window.addEventListener('keydown', (event) => {
  if (event.code !== 'AltLeft' && event.code !== 'AltRight') return;
  const field = document.activeElement;
  before = typeof field?.value === 'string' && typeof field.selectionStart === 'number'
    ? { field, value: field.value, start: field.selectionStart, end: field.selectionEnd }
    : null;
}, true);

function removeAccent() {
  mayBeHeld = true;
  if (!before || before.field !== document.activeElement) return;
  const { field, value, start, end } = before;
  if (!ACCENTS.some((accent) => field.value === value.slice(0, start) + accent + value.slice(end))) return;
  field.value = value;
  field.setSelectionRange(start, end);
}

// The key as it would have been without the accent, or null if it has none.
function withoutAccent({ key, code }) {
  if (code === 'Space' && ACCENTS.includes(key)) return ' ';
  if (key.length === 2 && ACCENTS.includes(key[0])) return key[1];
  const [letter, mark] = key.normalize('NFD');
  return key.length === 1 && mark ? letter : null;
}

window.addEventListener('keydown', (event) => {
  if (!mayBeHeld || ['Alt', 'Shift', 'Control', 'Meta', 'CapsLock'].includes(event.key)) return;
  if (event.altKey) return; // the shortcut again
  mayBeHeld = false;
  const letter = withoutAccent(event);
  if (letter === null) return;
  event.preventDefault();
  event.stopPropagation();
  // A terminal takes the letter itself; any other field gets it typed in.
  const typed = new CustomEvent('type-letter', { detail: letter, bubbles: true, cancelable: true });
  if (event.target.dispatchEvent(typed)) document.execCommand('insertText', false, letter);
}, true);

// Run `action` on Option+`code`. If it returns false, the key is left alone.
export function onOption(code, action) {
  window.addEventListener('keydown', (event) => {
    if (event.code !== code || !event.altKey || event.metaKey || event.ctrlKey) return;
    if (document.querySelector('dialog[open]')) return;
    if (event.repeat) { event.preventDefault(); event.stopPropagation(); return; }
    if (code === 'Backquote') removeAccent();
    if (action() === false) return;
    event.preventDefault();
    event.stopPropagation();
  }, true);
}
