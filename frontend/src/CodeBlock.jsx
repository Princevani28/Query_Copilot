import { useEffect, useMemo, useState } from "react";

const SQL_KW = /\b(SELECT|FROM|WHERE|GROUP BY|ORDER BY|LIMIT|OFFSET|JOIN|LEFT|RIGHT|FULL|INNER|OUTER|CROSS|ON|AS|AND|OR|NOT|IN|EXISTS|COUNT|SUM|AVG|MIN|MAX|DISTINCT|DESC|ASC|HAVING|WITH|CASE|WHEN|THEN|ELSE|END|BETWEEN|LIKE|IS|NULL|OVER|PARTITION BY|RANK|ROW_NUMBER|DENSE_RANK|UNION|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|TOP|FETCH|FIRST|ROWS|ONLY|COALESCE|CAST|EXTRACT|DATE_TRUNC)\b/gi;
const PY_KW = /\b(import|from|as|def|return|for|in|if|else|elif|print|with|lambda|and|or|not|None|True|False)\b/g;
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

function highlight(line, kind) {
  const kw = kind === "sql" ? SQL_KW : PY_KW;
  return esc(line)
    .replace(/('[^']*'|"[^"]*")/g, (m) => `\u0001${m}\u0002`)
    .replace(/\b(\d+(?:\.\d+)?)\b/g, '<span class="tk-num">$1</span>')
    .replace(kw, (m) => `<span class="tk-kw">${m}</span>`)
    .replace(/\u0001/g, '<span class="tk-str">')
    .replace(/\u0002/g, "</span>");
}

export default function CodeBlock({ code, kind, animate, filename, onRun, running, execution }) {
  const [n, setN] = useState(animate ? 0 : code.length);
  const [copied, setCopied] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(code);
  const done = n >= code.length || draft !== code;

  useEffect(() => { setDraft(code); setEditing(false); }, [code]);
  useEffect(() => {
    if (!animate || window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setN(code.length); return undefined; }
    const step = Math.max(2, Math.ceil(code.length / 80));
    let raf, cur = 0;
    const tick = () => { cur = Math.min(code.length, cur + step); setN(cur); if (cur < code.length) raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [code, animate]);

  const lines = useMemo(
    () => (draft === code ? draft.slice(0, n) : draft).split("\n"),
    [code, draft, n],
  );

  const copy = async () => {
    await navigator.clipboard.writeText(draft);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([draft + "\n"], { type: "text/plain" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: filename });
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className={`code ${kind}`}>
      <div className="codebar">
        <span className="dots"><i /><i /><i /></span>
        <span className="fname">{filename}</span>
        <span className="spacer" />
        {!done && <button className="mini" onClick={() => setN(code.length)}>Skip</button>}
        <button className="mini" onClick={() => setEditing((value) => !value)}>{editing ? "View" : "Edit"}</button>
        {onRun && (
          <button className="mini hot" disabled={running || !draft.trim()} onClick={() => onRun(draft)}>
            {running ? (kind === "python" ? "Running…" : "Checking…") : kind === "python" ? "Run" : "Preview"}
          </button>
        )}
        <button className="mini" onClick={download}>Download</button>
        <button className="mini hot" onClick={copy}>{copied ? "Copied ✓" : "Copy"}</button>
      </div>
      {editing ? (
        <textarea className="code-editor" aria-label={`Edit ${filename}`} value={draft} onChange={(e) => setDraft(e.target.value)} />
      ) : (
        <pre>
          <code>
            {lines.map((l, i) => (
              <div className="ln" key={i}>
                <span className="no">{i + 1}</span>
                <span className="tx" dangerouslySetInnerHTML={{ __html: highlight(l, kind) || "&nbsp;" }} />
                {!done && i === lines.length - 1 && <span className="caret" />}
              </div>
            ))}
          </code>
        </pre>
      )}
      {execution && (
        <div className={`execution-result ${execution.error || execution.errors?.length ? "has-error" : ""}`}>
          <strong>
            {execution.type === "sql"
              ? execution.valid ? "Valid SQL preview · not executed" : "SQL preview rejected"
              : execution.timed_out ? "Python run timed out" : execution.error ? "Python run failed" : "Python output"}
          </strong>
          {execution.type === "sql" ? (
            <>
              {execution.preview && <pre>{execution.preview}</pre>}
              {execution.errors?.map((error) => <p key={error}>{error}</p>)}
              {execution.warnings?.map((warning) => <small key={warning}>{warning}</small>)}
            </>
          ) : (
            <>
              {execution.stdout ? <pre>{execution.stdout}</pre> : !execution.error && <p>(No output)</p>}
              {execution.stderr && <pre className="execution-stderr">{execution.stderr}</pre>}
              {execution.error && <p>{execution.error}</p>}
              <small>{execution.duration_ms} ms</small>
            </>
          )}
        </div>
      )}
    </div>
  );
}
