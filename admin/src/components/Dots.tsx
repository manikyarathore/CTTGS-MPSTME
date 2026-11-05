import { useEffect, useRef, useState } from "react";

const reduced = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

type P = [number, number, number];
type Shape = { name: string; pts: P[]; hot: boolean[] };

/** points for each shape, all inside a -1..1 box; `hot` points glow in the accent colour */
function makeShapes(N: number, seedIn = 7, busy?: number[]): Shape[] {
  let seed = seedIn;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const fill = (gen: (i: number) => [P, boolean]) => {
    const pts: P[] = [], hot: boolean[] = [];
    for (let i = 0; i < N; i++) { const [p, h] = gen(i); pts.push(p); hot.push(h); }
    return { pts, hot };
  };
  // ring: a thick donut of dots, a small cluster orbiting it
  const ring = fill((i) => {
    if (i < N * 0.1) { const a = rnd() * Math.PI * 2, r = Math.sqrt(rnd()) * 0.2; return [[0.62 + Math.cos(a) * r, -0.62 + Math.sin(a) * r, rnd() * 0.2], true]; }
    const a = rnd() * Math.PI * 2, r = 0.42 + rnd() * 0.42;
    return [[Math.cos(a) * r, Math.sin(a) * r * 0.98, (rnd() - 0.5) * 0.35], rnd() < 0.08];
  });
  // week: days x hours, booked cells glow
  const cols = 6, rows = 10, per = Math.ceil(N / (cols * rows));
  const booked = new Set<number>();
  if (busy && busy.length === cols * rows && busy.some((x) => x > 0)) {
    // the real week: the busiest ~40% of hours glow
    const cut = [...busy].sort((a, b) => b - a)[Math.floor(cols * rows * 0.4)] ?? 0;
    busy.forEach((x, i) => { if (x > 0 && x >= cut) booked.add(i); });
  } else for (let i = 0; i < cols * rows * 0.42; i++) booked.add(Math.floor(rnd() * cols * rows));
  const week = fill((i) => {
    const cell = Math.floor(i / per) % (cols * rows), k = i % per, side = Math.ceil(Math.sqrt(per));
    const c = cell % cols, r = Math.floor(cell / cols);
    const x = -0.95 + (c + 0.15 + (k % side) * (0.7 / side)) * (1.9 / cols);
    const y = -0.92 + (r + 0.15 + Math.floor(k / side) * (0.7 / side)) * (1.84 / rows);
    return [[x, y, 0], booked.has(cell)];
  });
  // monitor: a screen outline with a bar chart, on a stand
  const monitor = fill(() => {
    const u = rnd();
    if (u < 0.34) {                       // frame
      const t = rnd() * 4, e = Math.floor(t), f = t - e;
      const [x, y] = e === 0 ? [-0.9 + f * 1.8, -0.7] : e === 1 ? [0.9, -0.7 + f * 1.15] : e === 2 ? [0.9 - f * 1.8, 0.45] : [-0.9, 0.45 - f * 1.15];
      return [[x + (rnd() - .5) * .05, y + (rnd() - .5) * .05, (rnd() - .5) * .1], false];
    }
    if (u < 0.42) return [[(rnd() - .5) * 0.18, 0.47 + rnd() * 0.25, 0], false];          // neck
    if (u < 0.5) return [[(rnd() - .5) * 0.7, 0.72 + rnd() * 0.05, 0], false];             // foot
    const bars = [0.55, 0.85, 0.4, 0.95, 0.7], b = Math.floor(rnd() * bars.length);
    const x = -0.68 + b * 0.32 + rnd() * 0.18, h = bars[b] * 1.0;
    return [[x, 0.32 - rnd() * h, 0], b === 3 || b === 1];
  });
  // phone: rounded outline with a list of rows
  const phone = fill(() => {
    const u = rnd();
    if (u < 0.36) {
      const t = rnd() * 4, e = Math.floor(t), f = t - e;
      const [x, y] = e === 0 ? [-0.42 + f * 0.84, -0.9] : e === 1 ? [0.42, -0.9 + f * 1.8] : e === 2 ? [0.42 - f * 0.84, 0.9] : [-0.42, 0.9 - f * 1.8];
      return [[x + (rnd() - .5) * .05, y + (rnd() - .5) * .05, (rnd() - .5) * .08], false];
    }
    const row = Math.floor(rnd() * 5);
    return [[-0.32 + rnd() * 0.64, -0.68 + row * 0.3 + rnd() * 0.16, 0], row === 1 || row === 3];
  });
  return [
    { name: "Scattered sessions", ...ring },
    { name: "One clean week", ...week },
    { name: "Live solver score", ...monitor },
    { name: "Your own timetable", ...phone },
  ];
}

/**
 * A sculpture of dots that morphs between shapes (ring, week, dashboard, phone), streaking as it travels.
 * It turns towards the mouse and dots shy away from the cursor. Everything stays inside its own box.
 */
export function DotField({ className = "", cycle = true, caption = false, shape, busy }: { className?: string; cycle?: boolean; caption?: boolean; shape?: number; busy?: number[] }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [idx, setIdx] = useState(shape ?? 0);
  useEffect(() => {
    const cv = ref.current!;
    const ctx = cv.getContext("2d")!;
    const N = 900;
    const shapes = makeShapes(N, 7, busy);
    let colors = { ink: css("--ink") || "#0d0e12", acc: css("--acc") || "#ff4d1a" };
    const recolor = () => { colors = { ink: css("--ink") || "#0d0e12", acc: css("--acc") || "#ff4d1a" }; };
    window.addEventListener("themechange", recolor);
    const pos = shapes[0].pts.map(() => [0, 0] as [number, number]);
    const last = pos.map(() => [0, 0] as [number, number]);
    let cur = shape ?? (cycle ? 0 : 1), from = cur, k = 1, held = 0;
    setIdx(cur);                       // the caption restarts with the sculpture
    let w = 0, h = 0, dpr = 1, raf = 0, prev = performance.now(), started = false;
    const mouse = { x: 0, y: 0, px: -9999, py: -9999, tx: 0, ty: 0 };
    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      const r = cv.getBoundingClientRect();
      w = r.width; h = r.height;
      cv.width = Math.max(1, w * dpr); cv.height = Math.max(1, h * dpr);
    };
    const onMove = (e: PointerEvent) => {
      const r = cv.getBoundingClientRect();
      mouse.px = e.clientX - r.left; mouse.py = e.clientY - r.top;
      mouse.tx = (mouse.px / w - 0.5) * 2; mouse.ty = (mouse.py / h - 0.5) * 2;
    };
    const onLeave = () => { mouse.px = mouse.py = -9999; mouse.tx = mouse.ty = 0; };
    const still = reduced();
    const project = (p: P, t: number) => {
      const ry = mouse.x * 0.55 + Math.sin(t * 0.4) * 0.12, rx = mouse.y * 0.4;
      const cy = Math.cos(ry), sy = Math.sin(ry), cx = Math.cos(rx), sx = Math.sin(rx);
      const x1 = p[0] * cy - p[2] * sy, z1 = p[0] * sy + p[2] * cy;
      const y1 = p[1] * cx - z1 * sx, z2 = p[1] * sx + z1 * cx;
      const S = Math.min(w, h) * 0.44, q = 2.8 / (2.8 + z2);
      return [w / 2 + x1 * S * q, h / 2 + y1 * S * q, z2] as const;
    };
    const frame = (now: number) => {
      const dt = Math.min(0.05, (now - prev) / 1000); prev = now;
      const t = now / 1000;
      if (cycle && !still) {
        if (k >= 1) { held += dt; if (held > 3.2) { held = 0; from = cur; cur = (cur + 1) % shapes.length; k = 0; setIdx(cur); } }
        else k = Math.min(1, k + dt / 1.6);
      } else k = 1;
      const e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
      mouse.x += (mouse.tx - mouse.x) * 0.06; mouse.y += (mouse.ty - mouse.y) * 0.06;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      const A = shapes[from], B = shapes[cur];
      const travel = Math.sin(Math.PI * e);                // 0 at rest, 1 mid-flight
      for (let i = 0; i < N; i++) {
        const a = A.pts[i], b = B.pts[i];
        // mid-flight dots swirl out a little (but the canvas box clips them: nothing leaves the frame)
        const sw = travel * 0.35, ang = i * 2.399;
        const p: P = [a[0] + (b[0] - a[0]) * e + Math.cos(ang) * sw * 0.5, a[1] + (b[1] - a[1]) * e + Math.sin(ang) * sw * 0.3,
          a[2] + (b[2] - a[2]) * e + Math.sin(ang * 1.7) * sw];
        let [X, Y, z] = project(p, t);
        const dx = X - mouse.px, dy = Y - mouse.py, d2 = dx * dx + dy * dy;
        if (d2 < 7000) { const f = (7000 - d2) / 7000 * 16, d = Math.sqrt(d2) || 1; X += dx / d * f; Y += dy / d * f; }
        if (!started) { pos[i][0] = X; pos[i][1] = Y; }
        last[i][0] = pos[i][0]; last[i][1] = pos[i][1];
        pos[i][0] += (X - pos[i][0]) * 0.3; pos[i][1] += (Y - pos[i][1]) * 0.3;
        const isHot = (e > 0.5 ? B.hot[i] : A.hot[i]);
        const depth = Math.max(0, Math.min(1, (1 - z) / 2));
        ctx.globalAlpha = (isHot ? 0.95 : 0.3 + 0.55 * depth) * (1 - travel * 0.25);
        const col = isHot ? colors.acc : colors.ink;
        const vx = pos[i][0] - last[i][0], vy = pos[i][1] - last[i][1], v = Math.hypot(vx, vy);
        if (v > 1.2) {                                       // streak while moving
          ctx.strokeStyle = col; ctx.lineWidth = isHot ? 2.2 : 1.6; ctx.lineCap = "round";
          ctx.beginPath(); ctx.moveTo(pos[i][0] - vx * 3, pos[i][1] - vy * 3); ctx.lineTo(pos[i][0], pos[i][1]); ctx.stroke();
        } else {
          ctx.fillStyle = col;
          ctx.beginPath(); ctx.arc(pos[i][0], pos[i][1], (isHot ? 2.2 : 1.5) * (0.75 + depth * 0.5), 0, Math.PI * 2); ctx.fill();
        }
      }
      started = true;
      ctx.globalAlpha = 1;
      if (!still) raf = requestAnimationFrame(frame);
    };
    resize();
    const ro = new ResizeObserver(() => { resize(); if (still) frame(performance.now()); });
    ro.observe(cv);
    cv.addEventListener("pointermove", onMove);
    cv.addEventListener("pointerleave", onLeave);
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); window.removeEventListener("themechange", recolor);
      cv.removeEventListener("pointermove", onMove); cv.removeEventListener("pointerleave", onLeave); };
  }, [cycle, shape, busy?.join(",")]); // eslint-disable-line
  const names = ["Scattered sessions", "One clean week", "Live solver score", "Your own timetable"];
  return (
    <div className={`relative h-full w-full overflow-hidden ${className}`}>
      <canvas ref={ref} aria-hidden className="block h-full w-full" />
      {caption && (
        <div className="pointer-events-none absolute inset-x-0 bottom-4 flex items-center justify-center gap-3">
          <span className="flex items-center gap-2 rounded-full border border-grid bg-sheet/80 px-3 py-1 text-[12px] font-medium backdrop-blur">
            <span className="size-2 rounded-full bg-signal" />{names[idx]}
          </span>
          <span className="flex gap-1">{names.map((_, i) => <i key={i} className={`h-1 rounded-full transition-all ${i === idx ? "w-5 bg-ink" : "w-1.5 bg-grid-strong"}`} />)}</span>
        </div>
      )}
    </div>
  );
}

/** first visit in a browser session: a counter from 000% while the dots gather, then the app slides in */
export function Loader({ onDone }: { onDone: () => void }) {
  const [n, setN] = useState(0);
  const [out, setOut] = useState(false);
  useEffect(() => {
    if (reduced()) { onDone(); return; }
    const t0 = performance.now(), dur = 1500;
    let raf = 0;
    const step = (now: number) => {
      const k = Math.min(1, (now - t0) / dur);
      setN(Math.round(100 * (1 - Math.pow(1 - k, 3))));
      if (k < 1) raf = requestAnimationFrame(step);
      else { setOut(true); setTimeout(onDone, 650); }
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, []); // eslint-disable-line
  return (
    <div className={`fixed inset-0 z-[100] flex flex-col justify-between bg-paper p-6 transition-transform duration-700 ease-[cubic-bezier(.7,0,.2,1)] md:p-10 ${out ? "-translate-y-full" : ""}`}
      role="status" aria-label="Loading">
      <div className="label flex items-center gap-2"><span className="size-2 rounded-full bg-signal" />Timetable studio</div>
      <div className="mx-auto h-[38vh] w-full max-w-[560px]"><DotField cycle={false} shape={1} /></div>
      <div className="flex items-end justify-between gap-6">
        <p className="max-w-[24ch] text-sm text-ink-2">Collecting scattered sessions into one clean week<span className="blink">_</span></p>
        <span className="mono text-[clamp(56px,12vw,160px)] font-semibold leading-none tracking-tighter">{String(n).padStart(3, "0")}%</span>
      </div>
    </div>
  );
}

/** text that lights up word by word as it scrolls through the viewport; wrap words in *stars* to use the accent */
export function Highlight({ text, className = "" }: { text: string; className?: string }) {
  const ref = useRef<HTMLParagraphElement>(null);
  const words = text.split(/\s+/);
  const [lit, setLit] = useState(reduced() ? words.length : 0);
  useEffect(() => {
    if (reduced()) return;
    const el = ref.current!;
    const scroller = el.closest("main")?.parentElement?.parentElement || window;
    const update = () => {
      const r = el.getBoundingClientRect(), vh = window.innerHeight;
      const k = Math.min(1, Math.max(0, (vh * 0.98 - r.top) / (vh * 0.42)));
      setLit(Math.round(k * words.length));
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    scroller.addEventListener?.("scroll", update, { passive: true });
    return () => { window.removeEventListener("scroll", update); scroller.removeEventListener?.("scroll", update); };
  }, [text]); // eslint-disable-line
  return (
    <p ref={ref} className={className}>
      {words.map((w, i) => {
        const acc = /^\*.*\*[.,]?$/.test(w);
        return <span key={i} className={`hl-word ${i < lit ? "on" : ""} ${acc ? "acc" : ""}`}>{w.replace(/\*/g, "")}{" "}</span>;
      })}
    </p>
  );
}
