// Alerts on this device: spoken by this page while it can play sound, and shown
// as a notification by sw.js when it cannot.

import { api } from './api.js';

const KEY = 'agentwire.alerts-device'; // this browser's id, while alerts are on
const toggle = document.getElementById('alerts');
const note = document.getElementById('alerts-note');
const device = () => localStorage.getItem(KEY);

let socket;
let sound;
let waiting = 0; // clips playing or about to
let last = Promise.resolve();

function say(text) {
  note.textContent = text;
  note.hidden = !text;
}

function send(message) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
}

export function pageConnected(ws) {
  socket = ws;
  if (device()) send({ alerts: device() });
}

// The browser holds this back until someone has touched the page, so that it
// finishes is the proof that a clip would be heard.
const unlock = () => (sound ??= new AudioContext()).resume();

export async function offered(offer) {
  await unlock();
  send({ ready: offer });
}

async function play(audio) {
  const clip = sound.createBufferSource();
  clip.buffer = await sound.decodeAudioData(Uint8Array.from(atob(audio), (c) => c.charCodeAt(0)).buffer);
  clip.connect(sound.destination);
  await unlock();
  await new Promise((resolve) => { clip.onended = resolve; clip.start(); });
}

// One at a time. In between, let go of the device's speaker.
export function playAlert(audio) {
  waiting += 1;
  last = last.then(() => play(audio)).catch(console.error).then(() => {
    waiting -= 1;
    if (!waiting) sound.suspend();
  });
}

// --- notifications -------------------------------------------------------------

async function worker() {
  const registration = await navigator.serviceWorker.register('/static/sw.js');
  const starting = registration.installing ?? registration.waiting;
  if (!registration.active && starting) {
    await new Promise((resolve) => {
      starting.onstatechange = () => { if (starting.state === 'activated') resolve(); };
    });
  }
  return registration;
}

const sameKey = (buffer, key) => btoa(String.fromCharCode(...new Uint8Array(buffer)))
  .replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '') === key;

async function subscribe() {
  const { key } = await api('GET', '/api/push');
  const { pushManager } = await worker();
  let subscription = await pushManager.getSubscription();
  if (subscription && !sameKey(subscription.options.applicationServerKey, key)) {
    await subscription.unsubscribe();
    subscription = null;
  }
  subscription ??= await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  await api('PUT', `/api/push/${device()}`, subscription);
}

async function setUpNotifications() {
  say('');
  try {
    if (!('PushManager' in window)) throw new Error('this browser has none');
    if (await Notification.requestPermission() !== 'granted') throw new Error('they are blocked for this site');
    await subscribe();
  } catch (error) {
    say(`No notifications: ${error.message}. Alerts play only while this page is running.`);
  }
}

async function turnOn() {
  unlock();
  localStorage.setItem(KEY, crypto.randomUUID());
  send({ alerts: device() });
  await setUpNotifications();
}

async function turnOff() {
  const id = device();
  localStorage.removeItem(KEY);
  send({ alerts: null });
  say('');
  try {
    await api('DELETE', `/api/push/${id}`);
    const registration = await navigator.serviceWorker?.getRegistration('/static/');
    await (await registration?.pushManager?.getSubscription())?.unsubscribe();
  } catch (error) {
    say(`Could not turn off notifications: ${error.message}`);
  }
}

toggle.checked = Boolean(device());
toggle.onchange = async () => {
  toggle.disabled = true;
  await (toggle.checked ? turnOn() : turnOff());
  toggle.disabled = false;
};
// The browser may have replaced its subscription, or the portal its key.
if (device()) setUpNotifications();

// --- opening the session an alert is about ---------------------------------------

export function onAlertClick(show) {
  const asked = new URLSearchParams(location.hash.slice(1)).get('session');
  if (asked) {
    history.replaceState(null, '', '/');
    show(asked);
  }
  if (navigator.serviceWorker) navigator.serviceWorker.onmessage = (event) => show(event.data.show);
}
