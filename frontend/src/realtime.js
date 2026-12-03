// Live updates from the site's realtime (socket.io) server, the same channel Frappe's desk uses.
// The server sends "titan_desk_update" ({lead, event}) for desk events such as an incoming WhatsApp message,
// and CRM sends "whatsapp_message" ({reference_doctype, reference_name}) when a message is added or its status changes.
import { io } from 'socket.io-client'
import { ref } from 'vue'

export const connected = ref(false)
let socket = null

function host(boot) {
  let origin = window.location.origin
  if (boot.dev_server) {
    // bench start: the realtime server runs on its own port (Frappe's desk does the same)
    const parts = origin.split(':')
    if (parts.length > 2) origin = parts[0] + ':' + parts[1]
    origin = origin + ':' + (boot.socketio_port || 9000)
  }
  return `${origin}/${boot.sitename}`
}

export function connect(boot) {
  if (socket || !boot?.sitename) return socket
  try {
    socket = io(host(boot), { withCredentials: true, reconnectionAttempts: 20, transports: ['websocket', 'polling'] })
    socket.on('connect', () => (connected.value = true))
    socket.on('disconnect', () => (connected.value = false))
    socket.on('connect_error', () => (connected.value = false))
  } catch {
    socket = null
  }
  return socket
}

// Listen for one or more events; returns a function that stops listening.
export function onRealtime(events, fn) {
  if (!socket) return () => {}
  const list = Array.isArray(events) ? events : [events]
  list.forEach((e) => socket.on(e, fn))
  return () => list.forEach((e) => socket.off(e, fn))
}

// The lead a realtime message is about, or null.
export function leadOf(msg) {
  if (!msg) return null
  if (msg.lead) return msg.lead
  if (msg.reference_doctype === 'CRM Lead') return msg.reference_name
  return null
}
