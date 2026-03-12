import axios from 'axios';

// Use Cloud Run (or any backend) URL when set; otherwise /api for Vite proxy to local backend (dev only).
// Only treat a non-empty string as "use this URL"; empty string, undefined, or whitespace → use proxy.
const raw = import.meta.env.VITE_API_URL;
const baseURL = typeof raw === 'string' && raw.trim() !== '' ? raw.trim().replace(/\/$/, '') : '/api';

if (import.meta.env.DEV) {
  console.log('[api] baseURL:', baseURL === '/api' ? '/api (proxy → local backend)' : baseURL);
}

const api = axios.create({
  baseURL,
  headers: { 'Content-Type': 'application/json' },
});

if (import.meta.env.DEV) {
  api.interceptors.response.use(
    (r) => r,
    (err) => {
      const msg = err.response
        ? `${err.response.status} ${err.response.statusText}`
        : err.code === 'ERR_NETWORK'
          ? 'Network error (is the backend running on port 8000?)'
          : err.message;
      console.error('[api]', err.config?.method?.toUpperCase(), err.config?.url, '→', msg);
      return Promise.reject(err);
    }
  );
}

export async function getTodos() {
  const { data } = await api.get('/todos');
  return data;
}

export async function createTodo(title, completed = false) {
  const { data } = await api.post('/todos', { title, completed });
  return data;
}

export async function updateTodo(id, updates) {
  const { data } = await api.put(`/todos/${id}`, updates);
  return data;
}

export async function deleteTodo(id) {
  await api.delete(`/todos/${id}`);
}

/**
 * Send a natural language message to the todo agent.
 * Returns { response, session_id, messages } so the UI can show full history.
 */
export async function agentChat(message, sessionId = null) {
  const body = { message };
  if (sessionId) body.session_id = sessionId;
  const { data } = await api.post('/agent/chat', body);
  return data;
}
