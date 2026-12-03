// Thin API client. All calls go through /api/v1 (nginx in Docker, Vite proxy in dev).
const BASE = "/api/v1";

async function request(path, { token, method = "GET", json, body } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (json) headers["Content-Type"] = "application/json";
  const res = await fetch(BASE + path, { method, headers, body: json ? JSON.stringify(json) : body });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data?.error?.message || `Request failed (${res.status})`);
    err.status = res.status;
    err.requestId = data?.error?.request_id || res.headers.get("X-Request-ID");
    throw err;
  }
  return data;
}

export const getMeta = () => request("/meta");
export const login = (username, password) => request("/auth/login", { method: "POST", json: { username, password } });
export const askText = (token, p) =>
  request("/query/text", {
    token,
    method: "POST",
    json: { question: p.question, session_id: p.session, mode: p.mode, dialect: p.dialect, output: p.output, schema_hint: p.schemaHint || null },
  });
export const askVoice = (token, blob, p) => {
  const form = new FormData();
  form.append("audio", blob, "voice." + (blob.type.includes("mp4") ? "m4a" : "webm"));
  form.append("mode", p.mode);
  form.append("dialect", p.dialect);
  form.append("output", p.output);
  form.append("schema_hint", p.schemaHint || "");
  return request(`/query/voice?session_id=${encodeURIComponent(p.session)}`, { token, method: "POST", body: form });
};
export const previewSql = (token, p) =>
  request("/execution/sql-preview", {
    token,
    method: "POST",
    json: { code: p.code, session_id: p.session, mode: p.mode, dialect: p.dialect },
  });
export const runPython = (token, p) =>
  request("/execution/python", {
    token,
    method: "POST",
    json: { code: p.code, session_id: p.session, mode: p.mode, dialect: p.dialect },
  });
export const getSessions = (token) => request("/history/sessions?limit=50", { token });
export const getSessionHistory = (token, sessionId) =>
  request(`/history?limit=200&session_id=${encodeURIComponent(sessionId)}`, { token });
export const getSessionLogs = (token, sessionId) =>
  request(`/history/${encodeURIComponent(sessionId)}/logs`, { token });
export const deleteSession = (token, sessionId) =>
  request(`/history/${encodeURIComponent(sessionId)}`, { token, method: "DELETE" });
export const logClientError = (token, entry) =>
  request("/history/client-error", { token, method: "POST", json: entry });
