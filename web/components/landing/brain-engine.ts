/**
 * The Clipdesk Brain: one small Canvas 2D particle system used by the hero,
 * the capability network and the final call to action.
 *
 * The same particles hold a position in three shapes and blend between them:
 *   scatter  loose creative fragments (frames, notes, questions, Shorts)
 *   brain    two hemispheres of linked nodes with seven capability hubs
 *   frame    a 16:9 video frame with a play mark (the finished project)
 *
 * No dependencies, no WebGL. Resolution is capped, the loop stops off screen
 * and when the tab is hidden, and reduced motion renders a single still.
 */

export type Shape = "scatter" | "brain" | "frame";

export type BrainState = {
  from: Shape;
  to: Shape;
  /** 0..1 blend from `from` to `to`. */
  mix: number;
  /** 0..1 how much signal travels through the links. */
  energy: number;
  /** Index into HUBS, or -1. */
  hub: number;
};

export type BrainColors = { ink: string; lime: string; coral: string; lavender: string; bg: string };

/** Capability hubs in shape space (x right, y down, roughly -1..1). */
export const HUBS = [
  { key: "research", label: "Research", x: -0.56, y: -0.42 },
  { key: "discover", label: "Discover", x: -0.76, y: 0.1 },
  { key: "understand", label: "Understand", x: -0.4, y: 0.5 },
  { key: "invent", label: "Invent", x: 0, y: -0.04 },
  { key: "write", label: "Write", x: 0.56, y: -0.42 },
  { key: "produce", label: "Produce", x: 0.76, y: 0.08 },
  { key: "learn", label: "Learn", x: 0.4, y: 0.5 },
] as const;

type Kind = "dot" | "frame" | "short" | "note" | "q";

type P = {
  s: [number, number]; // scatter
  b: [number, number]; // brain
  f: [number, number]; // frame
  delay: number;
  kind: Kind;
  tint: 0 | 1 | 2 | 3; // ink, lime, coral, lavender
  r: number;
  ph: number;
  fq: number;
  rot: number;
  hub: number;
  x: number;
  y: number;
};

type Pulse = { link: number; t: number; speed: number; dir: 1 | -1 };

function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

/* One hemisphere, seen from above: a half-walnut with a nearly straight inner
   edge and a scalloped outer edge (the folds). `inLobe` and `lobeOutline`
   share these numbers. */
const LOBE = { cx: 0.36, rx: 0.6, cy: 0.02, ry: 0.74, inner: 5.2, n: 2.5 };
const lobeWobble = (ang: number, outer: number) => 1 + outer * (0.045 * Math.sin(ang * 7 + 1.1) + 0.02 * Math.cos(ang * 3 + 0.4));

function inLobe(x: number, y: number, side: -1 | 1) {
  const dx = ((x - side * LOBE.cx) / LOBE.rx) * side;
  const dy = (y - LOBE.cy) / LOBE.ry;
  const wob = lobeWobble(Math.atan2(dy, dx), dx > 0 ? 1 : 0.15);
  return Math.pow(Math.abs(dx), LOBE.n) * (dx < 0 ? LOBE.inner : 1) + Math.pow(Math.abs(dy), LOBE.n) < Math.pow(wob, LOBE.n) * 0.86;
}

/** The hemisphere outline, for the drawn contour. */
function lobeOutline(side: -1 | 1, steps = 120): [number, number][] {
  const out: [number, number][] = [];
  const e = 2 / LOBE.n;
  for (let i = 0; i <= steps; i++) {
    // Start at the top of the cleft so the line draws outward and around.
    const ang = -Math.PI / 2 + (i / steps) * Math.PI * 2;
    const c = Math.cos(ang);
    const sn = Math.sin(ang);
    const wob = lobeWobble(ang, c > 0 ? 1 : 0.15);
    const inner = c < 0 ? Math.pow(LOBE.inner, -1 / LOBE.n) : 1;
    out.push([
      side * (LOBE.cx + Math.sign(c) * Math.pow(Math.abs(c), e) * LOBE.rx * wob * inner),
      LOBE.cy + Math.sign(sn) * Math.pow(Math.abs(sn), e) * LOBE.ry * wob,
    ]);
  }
  return out;
}

function brainPoints(n: number, rand: () => number): [number, number][] {
  const pts: [number, number][] = HUBS.map((h) => [h.x, h.y]);
  // Best-candidate sampling: even spacing without a grid.
  let guard = 0;
  while (pts.length < n && guard++ < n * 40) {
    let best: [number, number] | null = null;
    let bestD = -1;
    for (let k = 0; k < 12; k++) {
      const x = rand() * 2.1 - 1.05;
      const y = rand() * 1.8 - 0.9;
      if (!inLobe(x, y, x < 0 ? -1 : 1)) continue;
      let d = Infinity;
      for (const q of pts) {
        const dd = (q[0] - x) ** 2 + (q[1] - y) ** 2;
        if (dd < d) d = dd;
      }
      if (d > bestD) {
        bestD = d;
        best = [x, y];
      }
    }
    if (best) pts.push(best);
  }
  return pts;
}

function framePoints(n: number, rand: () => number): [number, number][] {
  const pts: [number, number][] = [];
  const w = 0.98;
  const h = w * (9 / 16);
  const outline = Math.round(n * 0.62);
  const per = 2 * (2 * w + 2 * h);
  for (let i = 0; i < outline; i++) {
    let d = (i / outline) * per;
    let x: number;
    let y: number;
    if (d < 2 * w) [x, y] = [-w + d, -h];
    else if ((d -= 2 * w) < 2 * h) [x, y] = [w, -h + d];
    else if ((d -= 2 * h) < 2 * w) [x, y] = [w - d, h];
    else [x, y] = [-w, h - (d - 2 * w)];
    pts.push([x, y]);
  }
  // Play triangle.
  const tri: [number, number][] = [
    [-0.13, -0.2],
    [0.2, 0],
    [-0.13, 0.2],
  ];
  const triN = Math.round(n * 0.2);
  for (let i = 0; i < triN; i++) {
    const seg = Math.floor((i / triN) * 3);
    const t = ((i / triN) * 3) % 1;
    const a = tri[seg];
    const b = tri[(seg + 1) % 3];
    pts.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
  }
  // A caption / progress line along the bottom.
  while (pts.length < n) {
    const t = rand();
    pts.push([-w * 0.82 + t * w * 1.2, h * 0.72]);
  }
  return pts;
}

export function createBrain(
  canvas: HTMLCanvasElement,
  opts: { count?: number; colors: BrainColors; seed?: number; scale?: number; center?: [number, number]; fps?: number },
) {
  const ctx = canvas.getContext("2d");
  const rand = rng(opts.seed ?? 7);
  const n = opts.count ?? 150;
  const state: BrainState = { from: "scatter", to: "brain", mix: 0, energy: 0, hub: -1 };
  let colors = opts.colors;
  let scaleK = opts.scale ?? 0.4;
  let center: [number, number] = opts.center ?? [0.5, 0.5];
  let w = 0;
  let h = 0;
  let dpr = 1;
  let raf = 0;
  let running = false;
  let t0 = 0;
  let pointer: [number, number] | null = null;
  let onFrame: ((t: number, dt: number) => void) | null = null;

  const bp = brainPoints(n, rand);
  const fp = framePoints(n, rand);
  const kinds: Kind[] = ["frame", "frame", "note", "q", "short", "dot", "dot", "note", "frame", "dot"];

  const parts: P[] = bp.map((b, i) => {
    const ang = rand() * Math.PI * 2;
    const rad = 0.75 + rand() * 1.35;
    const tr = rand();
    return {
      s: [Math.cos(ang) * rad * 1.25, Math.sin(ang) * rad * 0.82],
      b,
      f: fp[Math.floor(rand() * fp.length)],
      delay: rand(),
      kind: i < HUBS.length ? "dot" : kinds[Math.floor(rand() * kinds.length)],
      tint: tr < 0.1 ? 1 : tr < 0.17 ? 2 : tr < 0.24 ? 3 : 0,
      r: i < HUBS.length ? 5.5 : 1.3 + rand() * 1.9,
      ph: rand() * Math.PI * 2,
      fq: 0.25 + rand() * 0.5,
      rot: (rand() - 0.5) * 0.7,
      hub: i < HUBS.length ? i : -1,
      x: 0,
      y: 0,
    };
  });
  // Each particle takes a distinct frame point so the frame outline is even.
  const order = parts.map((_, i) => i).sort((a, b) => parts[a].b[0] - parts[b].b[0] || a - b);
  const fsorted = fp.map((p, i) => ({ p, i })).sort((a, b) => a.p[0] - b.p[0]);
  order.forEach((pi, k) => (parts[pi].f = fsorted[k].p));

  // Links: nearest neighbours inside a hemisphere, plus a few bridges through "Invent".
  const links: [number, number][] = [];
  const seen = new Set<string>();
  const add = (a: number, b: number) => {
    const k = a < b ? `${a}-${b}` : `${b}-${a}`;
    if (a === b || seen.has(k)) return;
    seen.add(k);
    links.push([a, b]);
  };
  for (let i = 0; i < n; i++) {
    const a = parts[i].b;
    const near = parts
      .map((p, j) => ({ j, d: (p.b[0] - a[0]) ** 2 + (p.b[1] - a[1]) ** 2, same: Math.sign(p.b[0]) === Math.sign(a[0]) }))
      .filter((q) => q.j !== i && (q.same || Math.abs(a[0]) < 0.12))
      .sort((p, q) => p.d - q.d);
    const take = parts[i].hub >= 0 ? 5 : 3;
    for (let k = 0; k < take && k < near.length; k++) if (near[k].d < 0.075) add(i, near[k].j);
  }
  const invent = 3;
  parts
    .map((p, j) => ({ j, d: Math.hypot(p.b[0], p.b[1] + 0.04) }))
    .filter((q) => q.j !== invent)
    .sort((a, b) => a.d - b.d)
    .slice(0, 8)
    .forEach((q) => add(invent, q.j));
  const hubLinks: number[][] = HUBS.map((hb) =>
    links
      .map((l, i) => ({ i, d: Math.min(Math.hypot(parts[l[0]].b[0] - hb.x, parts[l[0]].b[1] - hb.y), Math.hypot(parts[l[1]].b[0] - hb.x, parts[l[1]].b[1] - hb.y)) }))
      .filter((q) => q.d < 0.3)
      .map((q) => q.i),
  );

  const pulses: Pulse[] = [];
  const outlines = [lobeOutline(-1), lobeOutline(1)];

  function resize() {
    const r = canvas.getBoundingClientRect();
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    // Cap the backing store: a very large hero canvas does not need 2x.
    if (r.width * r.height * dpr * dpr > 2_600_000) dpr = Math.max(1, Math.sqrt(2_600_000 / (r.width * r.height)));
    w = r.width;
    h = r.height;
    canvas.width = Math.max(1, Math.round(w * dpr));
    canvas.height = Math.max(1, Math.round(h * dpr));
    if (!running) draw(performance.now());
  }

  function shapeWeight(s: Shape, local: number) {
    return (state.from === s ? 1 - local : 0) + (state.to === s ? local : 0);
  }

  function draw(now: number) {
    if (!ctx || w === 0) return;
    const t = (now - t0) / 1000;
    const unit = Math.min(w * 0.5, h * 0.62) * (scaleK / 0.4) * 0.8;
    const cx = w * center[0];
    const cy = h * center[1];
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    let brainAvg = 0;
    const spread = 0.55;
    for (const p of parts) {
      const local = ease(clamp((state.mix * (1 + spread) - p.delay * spread) / 1));
      const ws = shapeWeight("scatter", local);
      const wb = shapeWeight("brain", local);
      const wf = shapeWeight("frame", local);
      brainAvg += wb;
      const drift = 0.012 + ws * 0.085;
      const dx = Math.sin(t * p.fq + p.ph) * drift;
      const dy = Math.cos(t * p.fq * 0.8 + p.ph * 1.7) * drift;
      let x = cx + (p.s[0] * ws + p.b[0] * wb + p.f[0] * wf + dx) * unit;
      let y = cy + (p.s[1] * ws + p.b[1] * wb + p.f[1] * wf + dy) * unit;
      if (pointer) {
        const ddx = x - pointer[0];
        const ddy = y - pointer[1];
        const d2 = ddx * ddx + ddy * ddy;
        const push = 900 / (d2 + 2600);
        x += ddx * push * 0.45;
        y += ddy * push * 0.45;
      }
      p.x = x;
      p.y = y;
      (p as P & { ws: number }).ws = ws;
    }
    brainAvg /= parts.length;
    const frameAvg = 1 - brainAvg - parts.reduce((a, p) => a + (p as P & { ws: number }).ws, 0) / parts.length;

    // Links.
    const linkA = Math.pow(clamp(brainAvg), 2.2);
    if (linkA > 0.01) {
      // The two hemispheres draw themselves in as the fragments settle.
      const drawn = clamp((brainAvg - 0.55) / 0.45);
      if (drawn > 0) {
        ctx.globalAlpha = 0.9 * drawn;
        ctx.strokeStyle = colors.ink;
        ctx.lineWidth = 1.6;
        ctx.lineJoin = "round";
        for (const o of outlines) {
          const upto = Math.max(2, Math.round(o.length * ease(drawn)));
          ctx.beginPath();
          for (let i = 0; i < upto; i++) {
            const bx = cx + (o[i][0] + Math.sin(t * 0.6 + i * 0.4) * 0.004) * unit;
            const by = cy + o[i][1] * unit;
            if (i === 0) ctx.moveTo(bx, by);
            else ctx.lineTo(bx, by);
          }
          ctx.stroke();
        }
      }
      ctx.globalAlpha = 0.26 * linkA;
      ctx.strokeStyle = colors.ink;
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (const [a, b] of links) {
        ctx.moveTo(parts[a].x, parts[a].y);
        ctx.lineTo(parts[b].x, parts[b].y);
      }
      ctx.stroke();

      // Pulses: a highlighter stroke with an ink head.
      const want = Math.round(state.energy * (state.hub >= 0 ? 9 : 12));
      while (pulses.length < want) {
        const pool = state.hub >= 0 && hubLinks[state.hub].length && Math.random() < 0.8 ? hubLinks[state.hub] : null;
        const link = pool ? pool[Math.floor(Math.random() * pool.length)] : Math.floor(Math.random() * links.length);
        pulses.push({ link, t: 0, speed: 0.9 + Math.random() * 1.1, dir: Math.random() < 0.5 ? 1 : -1 });
      }
      ctx.lineCap = "round";
      for (let i = pulses.length - 1; i >= 0; i--) {
        const pu = pulses[i];
        pu.t += pu.speed / 60;
        if (pu.t >= 1.25) {
          pulses.splice(i, 1);
          continue;
        }
        const [a, b] = links[pu.link];
        const A = pu.dir === 1 ? parts[a] : parts[b];
        const B = pu.dir === 1 ? parts[b] : parts[a];
        const head = clamp(pu.t);
        const tail = clamp(pu.t - 0.45);
        ctx.globalAlpha = linkA;
        ctx.strokeStyle = colors.lime;
        ctx.lineWidth = 4.5;
        ctx.beginPath();
        ctx.moveTo(A.x + (B.x - A.x) * tail, A.y + (B.y - A.y) * tail);
        ctx.lineTo(A.x + (B.x - A.x) * head, A.y + (B.y - A.y) * head);
        ctx.stroke();
        ctx.fillStyle = colors.ink;
        ctx.beginPath();
        ctx.arc(A.x + (B.x - A.x) * head, A.y + (B.y - A.y) * head, 1.8, 0, Math.PI * 2);
        ctx.fill();
      }
    } else pulses.length = 0;

    // Frame outline support: a faint stroke once the frame has formed.
    if (frameAvg > 0.6) {
      const a = (frameAvg - 0.6) / 0.4;
      const fw = 0.98 * unit;
      const fh = fw * (9 / 16);
      ctx.globalAlpha = 0.5 * a;
      ctx.strokeStyle = colors.ink;
      ctx.lineWidth = 1.25;
      ctx.strokeRect(cx - fw, cy - fh, fw * 2, fh * 2);
      ctx.globalAlpha = a;
      ctx.fillStyle = colors.lime;
      ctx.beginPath();
      ctx.moveTo(cx - 0.13 * unit, cy - 0.2 * unit);
      ctx.lineTo(cx + 0.2 * unit, cy);
      ctx.lineTo(cx - 0.13 * unit, cy + 0.2 * unit);
      ctx.closePath();
      ctx.fill();
    }

    // Particles.
    const tints = [colors.ink, colors.lime, colors.coral, colors.lavender];
    for (const p of parts) {
      const ws = (p as P & { ws: number }).ws;
      const isHub = p.hub >= 0;
      if (ws > 0.02 && p.kind !== "dot") {
        // A fragment: visible while loose, shrinking as it is absorbed.
        const g = ws;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot * g + Math.sin(t * p.fq + p.ph) * 0.08 * g);
        ctx.globalAlpha = Math.min(1, g * 1.4) * 0.9;
        const k = (0.55 + g * 0.45) * (0.7 + p.r * 0.22) * clamp(w / 900, 0.62, 1.1);
        ctx.lineWidth = 1.25;
        ctx.strokeStyle = colors.ink;
        ctx.fillStyle = p.tint ? tints[p.tint] : colors.bg;
        if (p.kind === "frame") {
          ctx.fillRect(-17 * k, -9.5 * k, 34 * k, 19 * k);
          ctx.strokeRect(-17 * k, -9.5 * k, 34 * k, 19 * k);
          ctx.fillStyle = colors.ink;
          ctx.beginPath();
          ctx.moveTo(-3 * k, -4 * k);
          ctx.lineTo(4.5 * k, 0);
          ctx.lineTo(-3 * k, 4 * k);
          ctx.fill();
        } else if (p.kind === "short") {
          ctx.fillRect(-8 * k, -14 * k, 16 * k, 28 * k);
          ctx.strokeRect(-8 * k, -14 * k, 16 * k, 28 * k);
          ctx.fillStyle = colors.ink;
          ctx.fillRect(-5 * k, 7 * k, 10 * k, 1.5 * k);
        } else if (p.kind === "note") {
          ctx.fillRect(-14 * k, -12 * k, 28 * k, 24 * k);
          ctx.strokeRect(-14 * k, -12 * k, 28 * k, 24 * k);
          ctx.fillStyle = colors.ink;
          ctx.fillRect(-9 * k, -6 * k, 18 * k, 1.5 * k);
          ctx.fillRect(-9 * k, -1 * k, 13 * k, 1.5 * k);
          ctx.fillRect(-9 * k, 4 * k, 16 * k, 1.5 * k);
        } else {
          ctx.fillStyle = colors.ink;
          ctx.font = `600 ${Math.round(26 * k)}px Georgia, serif`;
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText("?", 0, 0);
        }
        ctx.restore();
      }
      const dotA = isHub ? 1 - ws : 1 - ws * (p.kind === "dot" ? 0.3 : 1);
      if (dotA > 0.02) {
        ctx.globalAlpha = dotA;
        if (isHub) {
          const active = state.hub === p.hub;
          const rr = p.r * (active ? 1.5 + Math.sin(t * 4) * 0.12 : 1) * clamp(w / 700, 0.8, 1.15);
          if (active) {
            ctx.strokeStyle = colors.ink;
            ctx.lineWidth = 1;
            ctx.globalAlpha = dotA * (0.5 - ((t * 0.7) % 1) * 0.5);
            ctx.beginPath();
            ctx.arc(p.x, p.y, rr + 6 + ((t * 0.7) % 1) * 22, 0, Math.PI * 2);
            ctx.stroke();
            ctx.globalAlpha = dotA;
          }
          ctx.fillStyle = colors.lime;
          ctx.strokeStyle = colors.ink;
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(p.x, p.y, rr, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        } else {
          ctx.fillStyle = p.tint === 1 ? colors.ink : tints[p.tint];
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
          ctx.fill();
          if (p.tint === 1) {
            ctx.fillStyle = colors.lime;
            ctx.beginPath();
            ctx.arc(p.x, p.y, p.r - 0.9, 0, Math.PI * 2);
            ctx.fill();
          }
        }
      }
    }
    ctx.globalAlpha = 1;
  }

  let prev = 0;
  // An optional frame cap: phones draw at 30 fps, which halves the canvas cost
  // without changing how the motion reads.
  const minFrame = opts.fps ? 1000 / opts.fps - 2 : 0;
  function loop(now: number) {
    if (!running) return;
    if (minFrame && now - prev < minFrame) {
      raf = requestAnimationFrame(loop);
      return;
    }
    const dt = Math.min(0.07, (now - prev) / 1000);
    prev = now;
    onFrame?.((now - t0) / 1000, dt);
    draw(now);
    raf = requestAnimationFrame(loop);
  }

  const ro = new ResizeObserver(resize);
  ro.observe(canvas);
  resize();

  return {
    state,
    /** Where a hub sits, as a fraction of the canvas box (for DOM labels). */
    hubPosition(i: number) {
      const unit = Math.min(w * 0.5, h * 0.62) * (scaleK / 0.4) * 0.8;
      return { x: (w * center[0] + HUBS[i].x * unit) / (w || 1), y: (h * center[1] + HUBS[i].y * unit) / (h || 1) };
    },
    setColors(c: BrainColors) {
      colors = c;
    },
    setScale(k: number) {
      scaleK = k;
    },
    setCenter(c: [number, number]) {
      center = c;
    },
    setPointer(p: [number, number] | null) {
      pointer = p;
    },
    onFrame(fn: ((t: number, dt: number) => void) | null) {
      onFrame = fn;
    },
    start() {
      if (running) return;
      running = true;
      prev = performance.now();
      if (!t0) t0 = prev;
      raf = requestAnimationFrame(loop);
    },
    stop() {
      running = false;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
    },
    /** Render one frame now (reduced motion, or after a state change while stopped). */
    still() {
      if (!t0) t0 = performance.now();
      draw(performance.now());
    },
    /** Render the frame for an explicit clock time in seconds (deterministic film capture). */
    renderAt(seconds: number) {
      t0 = 0;
      draw(seconds * 1000);
    },
    destroy() {
      running = false;
      if (raf) cancelAnimationFrame(raf);
      ro.disconnect();
      onFrame = null;
    },
  };
}

export type Brain = ReturnType<typeof createBrain>;
