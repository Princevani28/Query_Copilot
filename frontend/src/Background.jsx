import { useEffect, useRef } from "react";

const WORDS = ["SELECT", "JOIN", "WHERE", "GROUP BY", "COUNT(*)", "df.merge()", "HAVING", "ORDER BY", "pd.read_sql", "LEFT JOIN", "AVG()", "groupby", "WINDOW", "CTE", "LIMIT"];

// Animated "data constellation": drifting nodes that link up, react to the cursor, plus floating SQL/pandas tokens.
export default function Background() {
  const ref = useRef(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas.getContext("2d");
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const mouse = { x: -9999, y: -9999 };
    let w = 0, h = 0, raf = 0, nodes = [], glyphs = [];

    const resize = () => {
      w = window.innerWidth;
      h = window.innerHeight;
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      canvas.style.width = w + "px";
      canvas.style.height = h + "px";
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const n = Math.min(95, Math.floor((w * h) / 15000));
      nodes = Array.from({ length: n }, () => ({
        x: Math.random() * w, y: Math.random() * h,
        vx: (Math.random() - 0.5) * 0.28, vy: (Math.random() - 0.5) * 0.28, r: 0.8 + Math.random() * 1.7,
      }));
      glyphs = Array.from({ length: 16 }, (_, i) => ({
        x: Math.random() * w, y: Math.random() * h, vy: 0.12 + Math.random() * 0.3,
        t: WORDS[i % WORDS.length], s: 11 + Math.random() * 7, a: 0.05 + Math.random() * 0.11,
      }));
    };

    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      for (const g of glyphs) {
        if (!reduce) { g.y -= g.vy; if (g.y < -20) { g.y = h + 20; g.x = Math.random() * w; } }
        ctx.font = `${g.s}px "JetBrains Mono", monospace`;
        ctx.fillStyle = `rgba(120,200,230,${g.a})`;
        ctx.fillText(g.t, g.x, g.y);
      }
      for (const p of nodes) {
        if (!reduce) {
          p.x += p.vx; p.y += p.vy;
          if (p.x < 0 || p.x > w) p.vx *= -1;
          if (p.y < 0 || p.y > h) p.vy *= -1;
          const dx = p.x - mouse.x, dy = p.y - mouse.y, d2 = dx * dx + dy * dy;
          if (d2 < 22000) { const f = (1 - d2 / 22000) * 0.9; p.x += (dx / Math.sqrt(d2 || 1)) * f; p.y += (dy / Math.sqrt(d2 || 1)) * f; }
        }
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, 6.2832);
        ctx.fillStyle = "rgba(140,230,235,0.75)";
        ctx.fill();
      }
      for (let i = 0; i < nodes.length; i++) {
        for (let j = i + 1; j < nodes.length; j++) {
          const a = nodes[i], b = nodes[j], dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
          if (d2 < 15000) {
            ctx.strokeStyle = `rgba(90,190,220,${(1 - d2 / 15000) * 0.28})`;
            ctx.lineWidth = 0.7;
            ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
          }
        }
      }
      if (!reduce && !document.hidden) raf = requestAnimationFrame(draw);
      else if (!reduce) raf = requestAnimationFrame(draw);
    };

    const onMove = (e) => { mouse.x = e.clientX; mouse.y = e.clientY; };
    resize();
    draw();
    window.addEventListener("resize", resize);
    window.addEventListener("mousemove", onMove);
    return () => { cancelAnimationFrame(raf); window.removeEventListener("resize", resize); window.removeEventListener("mousemove", onMove); };
  }, []);

  return (
    <div className="bg" aria-hidden="true">
      <div className="aurora a1" /><div className="aurora a2" /><div className="aurora a3" />
      <div className="gridfloor" />
      <canvas ref={ref} />
      <div className="vignette" />
    </div>
  );
}
