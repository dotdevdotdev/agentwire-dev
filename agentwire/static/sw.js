// Shows an alert as a notification when the portal's page could not play it.

self.addEventListener('push', (event) => {
  const { session, text } = event.data.json();
  event.waitUntil(self.registration.showNotification(session || 'AgentWire', {
    body: text,
    icon: '/static/apple-touch-icon.png',
    tag: `agentwire:${session}`, // a session's newest alert replaces its last
    renotify: true,
    data: session,
  }));
});

self.addEventListener('notificationclick', (event) => {
  const session = event.notification.data;
  event.notification.close();
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    if (!pages.length) return self.clients.openWindow(`/#${new URLSearchParams({ session })}`);
    if (session) pages[0].postMessage({ show: session });
    return pages[0].focus();
  })());
});
