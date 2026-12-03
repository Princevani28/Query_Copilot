import { useState } from "react";

export const tablesToHint = (tables) =>
  tables
    .filter((t) => t.name.trim() && t.cols.trim())
    .map((t) => `${t.name.trim()}(${t.cols.trim()})`)
    .join("\n");

// Side panel where the user describes their own tables/columns (General mode) - the key to accurate, schema-aware output.
export default function SchemaStudio({ tables, setTables, raw, setRaw, tab, setTab, disabled, onClose }) {
  const [focus, setFocus] = useState(null);
  const update = (i, k, v) => setTables(tables.map((t, j) => (j === i ? { ...t, [k]: v } : t)));
  const hint = tablesToHint(tables);

  return (
    <aside className="studio glass" aria-label="Schema Studio">
      <div className="studio-head">
        <div>
          <h3>Schema Studio</h3>
          <p className="muted">Describe your tables once. Every question uses them.</p>
        </div>
        <button className="icon" onClick={onClose} aria-label="Close schema studio">✕</button>
      </div>

      {disabled ? (
        <p className="studio-off">You are in <b>Connected DB</b> mode: the schema is read from the database and filtered by your role. Switch to <b>General</b> to describe your own tables.</p>
      ) : (
        <>
          <div className="seg small" role="tablist">
            <button role="tab" aria-selected={tab === "builder"} className={tab === "builder" ? "on" : ""} onClick={() => setTab("builder")}>Builder</button>
            <button role="tab" aria-selected={tab === "paste"} className={tab === "paste" ? "on" : ""} onClick={() => setTab("paste")}>Paste DDL / text</button>
          </div>

          {tab === "builder" ? (
            <div className="tables">
              {tables.map((t, i) => (
                <div className={`tcard ${focus === i ? "focus" : ""}`} key={i} onFocus={() => setFocus(i)} onBlur={() => setFocus(null)}>
                  <div className="trow">
                    <span className="tglyph">▦</span>
                    <input className="tname" placeholder="table_name" value={t.name} onChange={(e) => update(i, "name", e.target.value)} />
                    <button className="icon sm" onClick={() => setTables(tables.filter((_, j) => j !== i))} aria-label="Remove table">🗑</button>
                  </div>
                  <textarea rows={2} placeholder="columns, separated, by commas (types optional)" value={t.cols} onChange={(e) => update(i, "cols", e.target.value)} />
                  <div className="chips">
                    {t.cols.split(",").map((c) => c.trim()).filter(Boolean).slice(0, 12).map((c, k) => <span className="chip" key={k}>{c}</span>)}
                  </div>
                </div>
              ))}
              <button className="btn ghost wide" onClick={() => setTables([...tables, { name: "", cols: "" }])}>＋ Add table</button>
            </div>
          ) : (
            <textarea className="rawbox" rows={12} value={raw} onChange={(e) => setRaw(e.target.value)}
              placeholder={"CREATE TABLE employees (\n  emp_id INT,\n  name TEXT,\n  dept_id INT,\n  salary NUMERIC\n);"} maxLength={4000} />
          )}
          <div className="preview">
            <span className="muted">Sent with your question</span>
            <pre>{(tab === "builder" ? hint : raw.trim()) || "— nothing yet. You can also just mention tables in your question."}</pre>
          </div>
        </>
      )}
    </aside>
  );
}
