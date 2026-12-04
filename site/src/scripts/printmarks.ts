// Background motif: printer's marks (crop marks, registration targets, cut lines, dashed fold lines) drifting
// slowly. Canvas 2D, transparent over the band colour, faded towards the text by a radial mask around the focus
// ([data-pm-anchor], e.g. the hero stage). Paused offscreen and in hidden tabs, at most 30 fps, one still frame
// with reduced motion. Host: data-pm="active" | "calm".

type Kind = 'crop' | 'reg' | 'cut' | 'fold';
interface Mark { kind: Kind; x: number; y: number; s: number; vertical: boolean; ax: number; ay: number; w: number; ph: number }
interface Field {
  host: HTMLElement; canvas: HTMLCanvasElement; ctx: CanvasRenderingContext2D;
  calm: boolean; visible: boolean; marks: Mark[]; rgb: string; gain: number; dpr: number;
}

// Small deterministic PRNG so every load draws the same composition.
function rng(seed: number) { return () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296); }

function makeMarks(calm: boolean, seed: number): Mark[] {
  const r = rng(seed);
  const kinds: Kind[] = calm ? ['crop', 'crop', 'reg', 'fold', 'cut', 'crop'] : ['crop', 'crop', 'crop', 'crop', 'reg', 'reg', 'cut', 'cut', 'fold', 'fold', 'crop', 'reg'];
  return kinds.map((kind, i) => ({
    kind,
    x: (i + 0.5) / kinds.length + (r() - 0.5) * 0.12,
    y: 0.1 + r() * 0.8,
    s: kind === 'reg' ? 9 + r() * 5 : 18 + r() * 14,
    vertical: r() < 0.5,
    ax: 0.01 + r() * 0.025, ay: 0.02 + r() * 0.04,
    w: 0.04 + r() * 0.05, ph: r() * Math.PI * 2,
  }));
}

function init() {
  const hosts = Array.from(document.querySelectorAll<HTMLElement>('[data-pm]'));
  if (!hosts.length) return;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const fields: Field[] = [];
  hosts.forEach((host, i) => {
    const canvas = host.querySelector<HTMLCanvasElement>('canvas.pm-field');
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return;
    const calm = host.dataset.pm !== 'active';
    fields.push({ host, canvas, ctx, calm, visible: true, marks: makeMarks(calm, 11 + i * 37), rgb: '232,146,60', gain: 1, dpr: 1 });
  });
  if (!fields.length) return;

  const readColour = () => {
    for (const f of fields) {
      const cs = getComputedStyle(f.host);
      f.rgb = cs.getPropertyValue('--motif').trim() || '232,146,60';
      f.gain = parseFloat(cs.getPropertyValue('--motif-gain')) || 1;
    }
  };
  readColour();

  const resize = () => {
    let changed = false;
    for (const f of fields) {
      const r = f.canvas.getBoundingClientRect();
      f.dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      const w = Math.max(2, Math.round(r.width * f.dpr)), h = Math.max(2, Math.round(r.height * f.dpr));
      if (f.canvas.width !== w || f.canvas.height !== h) { f.canvas.width = w; f.canvas.height = h; changed = true; }
    }
    return changed;
  };

  const focus = (f: Field): { x: number; y: number; r: number } => {
    const W = f.canvas.width, H = f.canvas.height;
    const a = f.host.querySelector<HTMLElement>('[data-pm-anchor]');
    const wide = W / f.dpr >= 1024;
    if (a) {
      const hr = f.canvas.getBoundingClientRect(), ar = a.getBoundingClientRect();
      const x = ((ar.left + ar.width / 2 - hr.left) / hr.width) * W, y = ((ar.top + ar.height / 2 - hr.top) / hr.height) * H;
      return { x, y, r: (wide ? 0.62 : 0.55) * Math.max(W * (wide ? 0.6 : 1), ar.height * f.dpr) };
    }
    // Calm band: a low pool along the bottom edge, below the text.
    return { x: W * 0.62, y: H * 1.1, r: Math.max(W * 0.55, H * 0.95) };
  };

  const draw = (f: Field, t: number) => {
    const { ctx, canvas } = f;
    const W = canvas.width, H = canvas.height, s = f.dpr;
    ctx.clearRect(0, 0, W, H);
    const k = (f.calm ? 0.45 : 1.1) * f.gain;
    const c = (a: number) => `rgba(${f.rgb},${(a * k).toFixed(3)})`;
    const tt = f.calm ? t * 0.6 : t;
    ctx.lineCap = 'butt';
    for (const m of f.marks) {
      const x = (m.x + m.ax * Math.sin(tt * m.w * 2 + m.ph)) * W;
      const y = (m.y + m.ay * Math.sin(tt * m.w * 2.6 + m.ph * 1.3)) * H;
      const L = m.s * s, gap = 6 * s;
      ctx.lineWidth = 1 * s; ctx.setLineDash([]); ctx.strokeStyle = c(0.42);
      ctx.beginPath();
      if (m.kind === 'crop') {
        // A corner's pair of crop marks, offset from the trim corner by the gap.
        const sx = m.vertical ? 1 : -1, sy = m.ph > Math.PI ? 1 : -1;
        ctx.moveTo(x - sx * gap, y); ctx.lineTo(x - sx * (gap + L), y);
        ctx.moveTo(x, y - sy * gap); ctx.lineTo(x, y - sy * (gap + L));
      } else if (m.kind === 'reg') {
        ctx.arc(x, y, L, 0, Math.PI * 2);
        ctx.moveTo(x - L * 1.6, y); ctx.lineTo(x + L * 1.6, y);
        ctx.moveTo(x, y - L * 1.6); ctx.lineTo(x, y + L * 1.6);
        ctx.stroke(); ctx.beginPath(); ctx.arc(x, y, L * 0.45, 0, Math.PI * 2);
      } else {
        const len = (m.kind === 'cut' ? 0.22 : 0.3) * (m.vertical ? H : W);
        if (m.kind === 'fold') { ctx.setLineDash([6 * s, 5 * s]); ctx.strokeStyle = c(0.36); }
        else ctx.strokeStyle = c(0.3);
        if (m.vertical) { ctx.moveTo(x, y - len / 2); ctx.lineTo(x, y + len / 2); }
        else { ctx.moveTo(x - len / 2, y); ctx.lineTo(x + len / 2, y); }
      }
      ctx.stroke();
    }
    // Fade towards the text: keep only a soft pool around the focus.
    const fc = focus(f);
    const g = ctx.createRadialGradient(fc.x, fc.y, 0, fc.x, fc.y, fc.r);
    g.addColorStop(0, 'rgba(0,0,0,1)'); g.addColorStop(0.55, 'rgba(0,0,0,0.6)'); g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.globalCompositeOperation = 'destination-in';
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    ctx.globalCompositeOperation = 'source-over';
  };

  const t0 = performance.now();
  let raf = 0, last = 0;
  const still = () => { for (const f of fields) draw(f, 14); };
  const frame = (now: number) => {
    raf = 0;
    if (document.hidden || !fields.some((f) => f.visible)) return;
    if (now - last >= 1000 / 30 - 2) {
      last = now;
      for (const f of fields) if (f.visible) draw(f, 14 + (now - t0) / 1000);
    }
    raf = requestAnimationFrame(frame);
  };
  const kick = () => {
    if (reduced.matches) { if (raf) cancelAnimationFrame(raf); raf = 0; still(); return; }
    if (!raf && !document.hidden) raf = requestAnimationFrame(frame);
  };
  const redraw = () => { const now = reduced.matches ? 14 : 14 + (performance.now() - t0) / 1000; for (const f of fields) draw(f, now); };
  const retheme = () => { readColour(); redraw(); };
  document.addEventListener('laydown-theme', retheme);
  matchMedia('(prefers-color-scheme: light)').addEventListener?.('change', retheme);
  new ResizeObserver(() => { if (resize()) redraw(); }).observe(document.documentElement);
  const io = new IntersectionObserver((es) => {
    for (const e of es) { const f = fields.find((x) => x.host === e.target); if (f) f.visible = e.isIntersecting; }
    kick();
  });
  for (const f of fields) io.observe(f.host);
  document.addEventListener('visibilitychange', kick);
  reduced.addEventListener?.('change', kick);
  resize(); redraw(); kick();
}

init();
