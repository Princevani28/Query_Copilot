import { useCallback, useEffect, useRef, useState } from "react";
import {
  askText,
  askVoice,
  deleteSession,
  getMeta,
  getSessionHistory,
  getSessionLogs,
  getSessions,
  logClientError,
  login,
  previewSql,
  runPython,
} from "./api.js";
import Background from "./Background.jsx";
import CodeBlock from "./CodeBlock.jsx";
import SchemaStudio, { tablesToHint } from "./SchemaStudio.jsx";
import { EXAMPLES, PLACEHOLDERS } from "./examples.js";

const newSession = () => "s" + Math.random().toString(36).slice(2, 10);
const STAGES = ["Reading your request", "Running guardrails", "Understanding your tables", "Writing the code", "Validating the result"];
const LABEL = { sql: "SQL", python: "Python", invalid: "Not answered" };
const loadJson = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };

function Logo({ big }) {
  return (
    <div className={`logo ${big ? "big" : ""}`}>
      <span className="mark"><i /><i /><i /></span>
      <span className="word">Query<b>Copilot</b></span>
    </div>
  );
}

function Login({ onLogin, meta }) {
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try { onLogin(await login(u, p)); } catch (x) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <main className="login">
      <form className="glass loginbox" onSubmit={submit}>
        <Logo big />
        <p className="tagline">Describe your data in plain words.<br />Get SQL or Python you can trust.</p>
        <label>Username<input value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" autoFocus /></label>
        <label>Password<input type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" /></label>
        {err && <p className="error" role="alert">{err}</p>}
        <button className="btn primary wide" disabled={busy || !u || !p}>{busy ? "Signing in…" : "Sign in"}</button>
        {meta?.demo_login && (
          <div className="demo">
            <span className="muted">Demo accounts</span>
            {["analyst", "viewer", "admin"].map((n) => (
              <button type="button" key={n} className="chip btnchip" onClick={() => { setU(n); setP("ChangeMe123"); }}>{n}</button>
            ))}
          </div>
        )}
        <p className="fine">Questions are masked for personal data, stored in your chats and never used to train models. Delete a chat transcript any time.</p>
      </form>
    </main>
  );
}

function Thinking() {
  const [i, setI] = useState(0);
  useEffect(() => { const t = setInterval(() => setI((x) => (x + 1) % STAGES.length), 1100); return () => clearInterval(t); }, []);
  return (
    <div className="msg bot thinking glass">
      <span className="orbit"><i /><i /><i /></span>
      <span key={i} className="stage">{STAGES[i]}…</span>
    </div>
  );
}

function Message({ m, onRetry, onExecute, execution, executing }) {
  if (m.role === "user") return <div className="msg user"><p>{m.text}</p></div>;
  if (m.error) return <div className="msg bot invalid glass"><div className="badge">Error</div><p>{m.error}</p></div>;
  const r = m.res;
  const ext = r.type === "python" ? "py" : "sql";
  return (
    <div className={`msg bot glass ${r.type}`}>
      <div className="mhead">
        <span className="badge">{LABEL[r.type]}</span>
        {r.dialect && r.type !== "invalid" && <span className="chip">{r.dialect}</span>}
        <span className="spacer" />
        {m.q && <button className="mini" onClick={() => onRetry(m.q)}>Edit &amp; retry</button>}
      </div>
      {r.type === "invalid" ? <p className="invalidtext">{r.content}</p> : (
        <CodeBlock
          code={r.content}
          kind={r.type}
          animate={m.animate}
          filename={`query.${ext}`}
          onRun={(code) => onExecute(m, code)}
          execution={execution}
          running={executing}
        />
      )}
      <p className="explain">{r.explanation}</p>
      {r.warnings?.length > 0 && <div className="warns">{r.warnings.map((w) => <span key={w} className={`wchip ${w.startsWith("Mock") ? "hot" : ""}`}>{w}</span>)}</div>}
      <p className="rid">request {r.request_id}</p>
    </div>
  );
}

function SessionLogs({ logs }) {
  if (!logs.length) return null;
  return (
    <details className="session-logs">
      <summary>Session diagnostics · {logs.length}</summary>
      <div className="session-log-list">
        {logs.map((log) => (
          <article
            className={`session-log ${
              !["allowed", "cache_hit", "sql_preview_valid", "python_executed"].includes(log.decision) ? "has-error" : ""
            }`}
            key={`${log.request_id}-${log.created_at}`}
          >
            <div className="session-log-head">
              <span>{log.decision}</span>
              <span>{new Date(log.created_at).toLocaleString()}</span>
            </div>
            <p>{log.blocked_reason || `Validator: ${log.validator_ok}`}</p>
            <small>Request {log.request_id} · {log.input_mode} · {log.latency_ms} ms</small>
          </article>
        ))}
      </div>
    </details>
  );
}

export default function App() {
  const [auth, setAuth] = useState(() => JSON.parse(sessionStorage.getItem("qc_auth") || "null"));
  const [meta, setMeta] = useState(null);
  const [session, setSession] = useState(newSession);
  const [mode, setMode] = useState(() => loadJson("qc_mode", "general"));
  const [dialect, setDialect] = useState(() => loadJson("qc_dialect", "postgresql"));
  const [output, setOutput] = useState("auto");
  const [tables, setTables] = useState(() => loadJson("qc_tables", [{ name: "", cols: "" }]));
  const [raw, setRaw] = useState(() => loadJson("qc_raw", ""));
  const [tab, setTab] = useState("builder");
  const [studio, setStudio] = useState(() => window.innerWidth > 1500);
  const [side, setSide] = useState(false);
  const [msgs, setMsgs] = useState([]);
  const [hist, setHist] = useState([]);
  const [sessionLogs, setSessionLogs] = useState([]);
  const [executionResults, setExecutionResults] = useState({});
  const [executing, setExecuting] = useState({});
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [rec, setRec] = useState(null);
  const [secs, setSecs] = useState(0);
  const [notice, setNotice] = useState("");
  const [ph, setPh] = useState(0);
  const endRef = useRef(null);
  const taRef = useRef(null);
  const token = auth?.access_token;

  useEffect(() => { getMeta().then(setMeta).catch(() => {}); }, []);
  useEffect(() => { localStorage.setItem("qc_mode", JSON.stringify(mode)); }, [mode]);
  useEffect(() => { localStorage.setItem("qc_dialect", JSON.stringify(dialect)); }, [dialect]);
  useEffect(() => { localStorage.setItem("qc_tables", JSON.stringify(tables)); }, [tables]);
  useEffect(() => { localStorage.setItem("qc_raw", JSON.stringify(raw)); }, [raw]);
  useEffect(() => { const t = setInterval(() => setPh((x) => (x + 1) % PLACEHOLDERS.length), 3800); return () => clearInterval(t); }, []);
  useEffect(() => { if (msgs.length || busy) endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [msgs, busy]);
  useEffect(() => {
    if (!rec) return undefined;
    const t = setInterval(() => setSecs((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [rec]);
  useEffect(() => { // cursor spotlight on glass panels
    const move = (e) => {
      const g = e.target.closest?.(".glass");
      if (!g) return;
      const r = g.getBoundingClientRect();
      g.style.setProperty("--sx", `${e.clientX - r.left}px`);
      g.style.setProperty("--sy", `${e.clientY - r.top}px`);
    };
    window.addEventListener("mousemove", move);
    return () => window.removeEventListener("mousemove", move);
  }, []);
  useEffect(() => { // "/" focuses the composer
    const k = (e) => { if (e.key === "/" && document.activeElement?.tagName !== "TEXTAREA" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); taRef.current?.focus(); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);

  const logout = useCallback(() => {
    sessionStorage.removeItem("qc_auth");
    setAuth(null);
    setMsgs([]);
    setHist([]);
    setSessionLogs([]);
    setExecutionResults({});
    setExecuting({});
  }, []);
  const guard = useCallback((e) => { if (e.status === 401) { logout(); return true; } return false; }, [logout]);
  const refresh = useCallback(async () => { try { setHist(await getSessions(token)); } catch (e) { guard(e); } }, [token, guard]);
  useEffect(() => { if (token) refresh(); }, [token, refresh]);

  const onLogin = (a) => { sessionStorage.setItem("qc_auth", JSON.stringify(a)); setAuth(a); };
  const schemaHint = mode === "general" ? (tab === "builder" ? tablesToHint(tables) : raw.trim()) : "";
  const opts = () => ({ session, mode, dialect, output, schemaHint });

  const send = async (fn, label, q) => {
    setBusy(true); setNotice("");
    setMsgs((m) => [...m, { role: "user", text: label }]);
    try {
      const res = await fn();
      setMsgs((m) => {
        const copy = [...m];
        if (res.transcript) copy[copy.length - 1] = { role: "user", text: `🎙 ${res.transcript}` };
        return [...copy, {
          role: "bot",
          res,
          q: q || res.transcript,
          animate: true,
          session_id: session,
          query_mode: mode,
          dialect,
        }];
      });
      refresh();
      try {
        setSessionLogs(await getSessionLogs(token, session));
      } catch (logsError) {
        if (guard(logsError)) return;
        setNotice("Could not refresh this session's diagnostic log.");
      }
    } catch (e) {
      if (!guard(e)) {
        setMsgs((m) => [...m, { role: "bot", error: e.message }]);
        try {
          await logClientError(token, {
            session_id: session,
            input_mode: label.startsWith("🎙") ? "voice" : "text",
            status_code: e.status || null,
            request_id: e.requestId || null,
          });
          refresh();
          setSessionLogs(await getSessionLogs(token, session));
        } catch (logError) {
          if (!guard(logError)) setNotice("Could not save this request failure to the session log.");
        }
      }
    } finally { setBusy(false); }
  };

  const submit = (e) => {
    e?.preventDefault();
    const q = text.trim();
    if (!q || busy) return;
    setText("");
    send(() => askText(token, { question: q, ...opts() }), q, q);
  };

  const executeCode = async (message, code) => {
    const requestId = message.res.request_id;
    const currentSession = message.session_id || session;
    const type = message.res.type;
    setExecuting((items) => ({ ...items, [requestId]: true }));
    setExecutionResults((items) => ({ ...items, [requestId]: null }));
    try {
      const options = {
        code,
        session: currentSession,
        mode: message.query_mode || mode,
        dialect: message.dialect || dialect,
      };
      const result = type === "sql" ? await previewSql(token, options) : await runPython(token, options);
      setExecutionResults((items) => ({ ...items, [requestId]: { ...result, type } }));
      refresh();
      try {
        setSessionLogs(await getSessionLogs(token, currentSession));
      } catch (logsError) {
        if (!guard(logsError)) setNotice("Execution completed, but the diagnostic log could not be refreshed.");
      }
    } catch (e) {
      if (guard(e)) return;
      setExecutionResults((items) => ({
        ...items,
        [requestId]: { type, error: e.message, errors: type === "sql" ? [e.message] : undefined },
      }));
      try {
        await logClientError(token, {
          session_id: currentSession,
          input_mode: "text",
          status_code: e.status || null,
          request_id: e.requestId || null,
        });
        refresh();
        setSessionLogs(await getSessionLogs(token, currentSession));
      } catch (logError) {
        if (!guard(logError)) setNotice("Could not save this execution failure to the session log.");
      }
    } finally {
      setExecuting((items) => ({ ...items, [requestId]: false }));
    }
  };

  const startRec = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
      const mr = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      const chunks = [];
      mr.ondataavailable = (e) => chunks.push(e.data);
      mr.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        send(() => askVoice(token, new Blob(chunks, { type: mr.mimeType || "audio/webm" }), opts()), "🎙 Voice question…");
      };
      mr.start(); setSecs(0); setRec(mr);
    } catch { setNotice("Microphone access was blocked. Allow it in your browser, or upload an audio file instead."); }
  };
  const stopRec = () => { rec?.stop(); setRec(null); };
  const upload = (e) => {
    const f = e.target.files?.[0]; e.target.value = "";
    if (f) send(() => askVoice(token, f, opts()), `🎙 ${f.name}`);
  };

  const openItem = async (h) => {
    setSession(h.session_id); setSide(false);
    setNotice("");
    try {
      const [turns, logs] = await Promise.all([
        getSessionHistory(token, h.session_id),
        getSessionLogs(token, h.session_id),
      ]);
      const chronological = turns.sort((a, b) => a.created_at.localeCompare(b.created_at));
      setMsgs(chronological.flatMap((turn) => [
        { role: "user", text: turn.question },
        {
          role: "bot",
          res: {
            type: turn.type,
            content: turn.content,
            explanation: "From your chat history.",
            warnings: [],
            request_id: turn.request_id,
          },
          q: turn.question,
          animate: false,
          session_id: h.session_id,
          query_mode: "general",
        },
      ]));
      setSessionLogs(logs);
    } catch (e) {
      if (!guard(e)) setNotice(`Could not load this chat: ${e.message}`);
    }
  };
  const removeSessionTranscript = async (chat) => {
    if (!window.confirm("Delete this chat transcript? Its diagnostic logs will be retained.")) return;
    try {
      await deleteSession(token, chat.session_id);
      const logs = await getSessionLogs(token, chat.session_id);
      await refresh();
      if (session === chat.session_id) {
        setMsgs([]);
        setSessionLogs(logs);
        setNotice("Chat transcript deleted. Diagnostic logs are retained.");
      }
    } catch (e) {
      if (!guard(e)) setNotice(`Could not delete this chat: ${e.message}`);
    }
  };
  const useExample = (ex) => {
    setMode("general"); setOutput(ex.output); setTables(ex.tables); setTab("builder"); setText(ex.question); setStudio(true);
    setTimeout(() => taRef.current?.focus(), 50);
  };

  if (!auth) return (<><Background /><Login onLogin={onLogin} meta={meta} /></>);

  const general = mode === "general";
  const tableCount = tables.filter((t) => t.name.trim()).length;

  return (
    <>
      <Background />
      <div className={`shell ${studio ? "with-studio" : ""}`}>
        <aside className={`side glass ${side ? "open" : ""}`}>
          <Logo />
          <button className="btn primary wide" onClick={() => {
            setSession(newSession());
            setMsgs([]);
            setSessionLogs([]);
            setExecutionResults({});
            setExecuting({});
            setNotice("");
            setSide(false);
          }}>＋ New chat</button>
          <nav aria-label="History">
            <p className="sidelabel">History</p>
            {hist.length === 0 && <p className="muted pad">Your chats will appear here.</p>}
            {hist.map((chat) => (
              <div key={chat.session_id} className={`item ${session === chat.session_id ? "active" : ""}`}>
                <button className="item-open" onClick={() => openItem(chat)} title={chat.title}>
                  <span className={`dot ${chat.has_transcript ? "sql" : "invalid"}`} />
                  <span className="itx">{chat.title}</span>
                  {chat.log_count > 0 && <span className="item-count">{chat.log_count}</span>}
                </button>
                {chat.has_transcript && (
                  <button
                    className="icon sm session-delete"
                    onClick={() => removeSessionTranscript(chat)}
                    title="Delete chat transcript"
                    aria-label={`Delete chat ${chat.title}`}
                  >×</button>
                )}
              </div>
            ))}
          </nav>
          <div className="foot">
            <span className="who">{auth.role}</span>
            <button className="link" onClick={logout}>Sign out</button>
          </div>
        </aside>

        <main className="chat">
          <header className="top glass">
            <button className="icon burger" onClick={() => setSide(!side)} aria-label="Toggle history">☰</button>
            <div className="seg" role="group" aria-label="Mode">
              <button className={general ? "on" : ""} onClick={() => setMode("general")} title="You describe the tables; any SQL dialect; no database needed">General</button>
              <button className={!general ? "on" : ""} onClick={() => setMode("database")} title="Use the connected database schema with role permissions">Connected DB</button>
            </div>
            <div className="seg" role="group" aria-label="Output">
              {["auto", "sql", "python"].map((o) => <button key={o} className={output === o ? "on" : ""} onClick={() => setOutput(o)}>{o === "auto" ? "Auto" : o === "sql" ? "SQL" : "Python"}</button>)}
            </div>
            {general && (
              <label className="dialect">
                <select aria-label="SQL dialect" value={dialect} onChange={(e) => setDialect(e.target.value)}>
                  {(meta?.dialects || [{ id: "postgresql", label: "PostgreSQL" }]).map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
                </select>
              </label>
            )}
            <span className="spacer" />
            <button className={`btn ghost studio-btn ${studio ? "on" : ""}`} onClick={() => setStudio(!studio)}>
              ▦ Schema{general && tableCount > 0 && <b className="count">{tableCount}</b>}
            </button>
          </header>

          {meta?.mock_llm && (
            <div className="banner" role="status">
              <b>Mock model active.</b> Answers are placeholders, not real AI output. In <code>.env</code> set <code>GROQ_API_KEY</code> (and keep only one <code>LLM_PROVIDER=groq</code> line), then run <code>docker compose up -d --force-recreate backend</code>.
            </div>
          )}

          <div className="stream" aria-live="polite">
            {msgs.length === 0 && (
              <section className="hero">
                <h1>Ask in plain words.<br /><span className="grad">Get SQL or Python.</span></h1>
                <p className="muted">
                  {general ? "Describe your tables in Schema Studio (or right in your question), pick a dialect, and ask." : "Querying the connected database with your role's permissions."}
                  {" "}SQL is preview-only. Python runs in an isolated sandbox.
                </p>
                <div className="examples">
                  {EXAMPLES.map((ex, i) => (
                    <button key={ex.title} className="ex glass" style={{ "--i": i }} onClick={() => useExample(ex)}>
                      <span className="exicon">{ex.icon}</span>
                      <span className="extag">{ex.tag}</span>
                      <span className="extitle">{ex.title}</span>
                      <span className="exq">{ex.question}</span>
                    </button>
                  ))}
                </div>
              </section>
            )}
            {msgs.map((m, i) => (
              <Message
                key={i}
                m={m}
                onRetry={(q) => { setText(q); taRef.current?.focus(); }}
                onExecute={executeCode}
                execution={executionResults[m.res?.request_id]}
                executing={executing[m.res?.request_id]}
              />
            ))}
            <SessionLogs logs={sessionLogs} />
            {busy && <Thinking />}
            <div ref={endRef} />
          </div>

          {notice && <p className="notice" role="status">{notice}</p>}

          <form className={`composer glass ${rec ? "recording" : ""}`} onSubmit={submit}>
            {rec ? (
              <div className="wave" aria-live="polite">
                <span className="bars">{Array.from({ length: 24 }, (_, i) => <i key={i} style={{ "--d": i }} />)}</span>
                <span className="timer">Listening… {String(Math.floor(secs / 60)).padStart(2, "0")}:{String(secs % 60).padStart(2, "0")}</span>
              </div>
            ) : (
              <textarea ref={taRef} value={text} onChange={(e) => setText(e.target.value)} rows={2} maxLength={1000}
                placeholder={PLACEHOLDERS[ph]} aria-label="Your question"
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) submit(e); }} />
            )}
            <div className="actions">
              <span className="count-chars">{rec ? "" : `${text.length}/1000 · press / to focus`}</span>
              <span className="spacer" />
              {rec
                ? <button type="button" className="btn danger" onClick={stopRec}>■ Stop &amp; send</button>
                : <button type="button" className="btn ghost" onClick={startRec} disabled={busy}>🎙 Speak</button>}
              <label className="btn ghost">Upload audio<input type="file" accept="audio/*" onChange={upload} hidden /></label>
              <button className="btn primary send" disabled={busy || !text.trim() || !!rec}>Generate <span aria-hidden>→</span></button>
            </div>
          </form>
        </main>

        {studio && (
          <SchemaStudio tables={tables} setTables={setTables} raw={raw} setRaw={setRaw} tab={tab} setTab={setTab} disabled={!general} onClose={() => setStudio(false)} />
        )}
      </div>
    </>
  );
}
