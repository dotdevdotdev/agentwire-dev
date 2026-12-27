// Option shortcuts. They match the physical key, because Option changes the
// character, and run in capture on window, so a terminal never types them.

// In Safari, Option+` puts an accent in the focused field before its keydown
// arrives. Remember the field when Option goes down, and put it back.
const ACCENTS = ['`', '´', '¨', 'ˆ', '˜', '^', '~'];
let before = null;

window.addEventListener('keydown', (event) => {
  if (event.code !== 'AltLeft' && event.code !== 'AltRight') return;
  const field = document.activeElement;
  before = typeof field?.value === 'string' && typeof field.selectionStart === 'number'
    ? { field, value: field.value, start: field.selectionStart, end: field.selectionEnd }
    : null;
}, true);

function removeAccent() {
  if (!before || before.field !== document.activeElement) return;
  const { field, value, start, end } = before;
  if (!ACCENTS.some((accent) => field.value === value.slice(0, start) + accent + value.slice(end))) return;
  field.value = value;
  field.setSelectionRange(start, end);
}

// Run `action` on Option+`code`. If it returns false, the key is left alone.
export function onOption(code, action) {
  window.addEventListener('keydown', (event) => {
    if (event.code !== code || !event.altKey || event.metaKey || event.ctrlKey) return;
    if (document.querySelector('dialog[open]')) return;
    if (!event.repeat && action() === false) return;
    event.preventDefault();
    event.stopPropagation();
    removeAccent();
  }, true);
}
