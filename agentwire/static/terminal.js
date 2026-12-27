// One session's live terminal.

import { connect } from './api.js';

const encoder = new TextEncoder();
const FONT_KEY = 'agentwire.font-size';

const narrow = matchMedia('(max-width: 768px)');

export const fontSize = () => Number(localStorage.getItem(FONT_KEY)) || (narrow.matches ? 20 : 16);

// `size` null goes back to the default, which depends on the window's width.
export function saveFontSize(size) {
  if (size === null) localStorage.removeItem(FONT_KEY);
  else localStorage.setItem(FONT_KEY, size);
}

export class TerminalPane {
  constructor(container, session, onEnded) {
    this.element = document.createElement('div');
    this.element.className = 'pane';
    this.screen = document.createElement('div');
    this.screen.className = 'screen';
    this.state = document.createElement('p');
    this.state.className = 'state';
    this.state.hidden = true;
    this.element.append(this.screen, this.state);
    container.append(this.element);

    this.term = new Terminal({
      cursorBlink: true,
      scrollback: 0, // tmux scrolls; this also gives the scrollbar's space to the text
      fontSize: fontSize(),
      fontFamily: '"FiraMono Nerd Font Mono", Menlo, Monaco, "Courier New", monospace',
      altClickMovesCursor: false,
      macOptionClickForcesSelection: true, // Option+drag selects, past tmux's mouse mode
      theme: { background: '#000000', foreground: '#e6edf3', cursor: '#2ea043', selectionBackground: 'rgba(46, 160, 67, 0.3)' },
    });
    this.fitter = new FitAddon.FitAddon();
    this.term.loadAddon(this.fitter);
    this.term.open(this.screen);
    this.fit();

    this.term.onData((data) => this.send(encoder.encode(data)));
    this.term.onBinary((data) => this.send(Uint8Array.from(data, (c) => c.charCodeAt(0))));
    this.term.onResize(() => this.sendSize());
    this.element.addEventListener('type-letter', (event) => { // from hotkeys.js
      event.preventDefault();
      this.send(encoder.encode(event.detail));
    });
    this.resizes = new ResizeObserver(() => this.fit());
    this.resizes.observe(this.screen);

    this.disconnect = connect({
      path: () => `/ws/terminal/${session.split('/').map(encodeURIComponent).join('/')}`
        + `?cols=${this.term.cols}&rows=${this.term.rows}`,
      open: (ws) => {
        this.ws = ws;
        this.term.reset();
        this.state.hidden = true;
        // A resize while connecting was never sent, so tmux has the old size.
        this.fit();
        this.sendSize();
      },
      message: (event) => this.term.write(new Uint8Array(event.data)),
      lost: () => this.say('Reconnecting…'),
      ended: onEnded,
    });
  }

  say(text) {
    this.state.textContent = text;
    this.state.hidden = false;
  }

  send(data) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(data);
  }

  sendSize() {
    this.send(JSON.stringify({ cols: this.term.cols, rows: this.term.rows }));
  }

  // A hidden pane keeps its size and its font until it is shown: xterm would
  // measure a new font as 0 wide there, and not measure it again.
  fit() {
    if (!this.screen.clientWidth || !this.screen.clientHeight) return;
    this.term.options.fontSize = fontSize();
    this.fitter.fit();
  }

  close() {
    this.disconnect();
    this.resizes.disconnect();
    this.term.dispose();
    this.element.remove();
  }
}
