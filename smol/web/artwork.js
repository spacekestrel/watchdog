// SPDX-License-Identifier: MPL-2.0
// Render tiny, flat-colour sprites on an integer grid. One path per colour.
function pixels(rows, colors) {
  const paths = {};
  rows.forEach((row, y) => {
    for (let i = 0; i < row.length;) {
      const letter = row[i],
        x = i++;
      while (row[i] === letter) i++;
      if (colors[letter]) paths[letter] = (paths[letter] || '') + `M${x} ${y}h${i - x}v1H${x}z`;
    }
  });
  return Object.entries(paths)
    .map(([key, d]) => `<path fill="${colors[key]}" d="${d}"/>`)
    .join('');
}
const backupBadge = pixels(
  [
    '......aaaa......',
    '....aabbbbaa....',
    '..aabbbbbbbbaa..',
    '.abbbbccccdddda.',
    '.abbccccccdddda.',
    '.abcccccccfddda.',
    '.abccccccffddda.',
    '.abccffcffdddda.',
    '..abccfffddddb..',
    '..abcccffddddb..',
    '...abcccddddb...',
    '....abccdddb....',
    '.....abcddb.....',
    '......abdb......',
    '.......bb.......',
  ],
  { a: '#9bf8d6', b: '#58d8ae', c: '#28957f', d: '#226564', f: '#eaffef' },
);
const worldBadge = pixels(
  [
    '.....aaaaaa.....',
    '...aaddaaaddb...',
    '..adddaddbdddb..',
    '.adddadssdbdddb.',
    '.aaaaaaaabbbbbb.',
    'aeddaddssddbdddb',
    'aeddaddssddbdddb',
    'aaaaaaaaabbbbbbb',
    'abddaddsdddbdddb',
    'abddaddsdddbdddb',
    '.abbbbbbbbbbbbb.',
    '.abddaddddbdddb.',
    '..abddaddbdddb..',
    '...abbdabbdbb...',
    '.....bbbbbb.....',
  ],
  { a: '#eadcff', b: '#be9bfd', s: '#8765c3', d: '#6751a0', e: '#bea2ff' },
);
function badge(art) {
  return `<svg class="badgeArt" viewBox="0 0 16 15" aria-hidden="true">${art}</svg>`;
}
// The same planted silhouette in the lilac palette of the portal animation.
const art = {
  origin: -1,
  base: 35,
  colors: {
    k: '#9160dc',
    d: '#a476f4',
    o: '#bb91ff',
    a: '#d1aaff',
    h: '#e9cdff',
    u: '#efdbff',
    w: '#fff8ff',
    f: '#f1ddff',
    s: '#dbb6ff',
    e: '#c298f8',
    t: '#9966e1',
  },
  rows: [
    '..kdoaaaahhk....',
    '..kdoaaaahhk....',
    '..kdoaaaahhk....',
    '..kdoaaaahk.....',
    '..kdoaaaahk.....',
    '.kddoaaahhk.....',
    '..kdoaaahuk.....',
    '..kdoaauuk......',
    '..kdausuwk......',
    '..kdsfwwwwk.....',
    '..ksfwwwwwwfk...',
    '.kesfwwwwwwwfk..',
    '.ksfwwwwfwwwffk.',
    '.ksfwwweswweswk.',
    '.kefwwwefwwefwk.',
    '.ktfffftffftffk.',
    '..kessstssstsk..',
    '...kkkkkkkkkk...',
  ],
};
// Assign the leftmost departing squares to the rightmost occupied cells.
// A one-to-one mapping keeps even the asymmetric silhouette intact.
function makeFlight(art) {
  let seed = 1551;
  const rand = () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  const cells = [];
  art.rows.forEach((row, y) =>
    [...row].forEach((ink, x) => {
      if (ink !== '.') cells.push({ x: 2 * x, y: art.origin + 2 * y, ink: art.colors[ink] });
    }),
  );
  cells.sort((a, b) => a.x - b.x || a.y - b.y);
  const target = [...cells].sort((a, b) => b.x - a.x || a.y - b.y);
  const palette = ['#eba6ff', '#c6a4ff', '#fff3ff', '#ce9eff', '#b987ff', '#ffd5fc'];
  return cells.map((cell, i) => {
    const start = (0.49 * i) / cells.length + 0.095 * rand();
    const end = 0.41 + (0.49 * i) / cells.length + 0.09 * rand();
    return {
      from: cell,
      to: target[i],
      start,
      end,
      lane: 5 + 30 * rand(),
      curve: rand() * 1.7 - 0.85,
      twist: rand() * 8 - 4,
      tint: palette[Math.floor(rand() * palette.length)],
      size: rand() < 0.65 ? 1 : 1.5,
      tail: rand() > 0.81,
    };
  });
}
art.flight = makeFlight(art);
const hopButton = () =>
  `<button type="button" class="mainAction" aria-label="Hop" title="Switch servers" ${attr('change')}><canvas width="352" height="164" aria-hidden="true"></canvas></button>`;
const phase = (x, a, b) => Math.min(1, Math.max(0, (x - a) / (b - a)));
function softStep(x, a, b) {
  const u = phase(x, a, b);
  return u * u * (3 - 2 * u);
}
function pawFrame(canvas, ms) {
  const ctx = canvas.getContext('2d');
  ctx.save();
  ctx.setTransform(4, 0, 0, 4, 0, 0);
  ctx.clearRect(0, 0, 88, 41);
  const grad = ctx.createLinearGradient(0, 2, 83, 41);
  grad.addColorStop(0, '#583595');
  grad.addColorStop(0.82, '#331c56');
  ctx.beginPath();
  ctx.roundRect(0.5, 0.5, 87, 40, 10.5);
  ctx.fillStyle = grad;
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = '#a172e5';
  ctx.stroke();
  ctx.beginPath();
  ctx.roundRect(1, 1, 86, 39, 10);
  ctx.clip();
  const t = (ms - 580) / 1390;
  const alpha = softStep(ms, 0, 115) * (1 - softStep(ms, 2820, 2990));
  const labelOut = 1 - softStep(t, 0.12, 0.27),
    labelIn = softStep(t, 0.71, 0.86);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'alphabetic';
  ctx.font = '710 16px system-ui, sans-serif';
  ctx.letterSpacing = '-0.32px';
  ctx.fillStyle = '#fffbff';
  ctx.globalAlpha = alpha * (labelOut + labelIn);
  ctx.fillText('Hop', t < 0.5 ? 62 : 26, 26);
  const dot = (x, y, n, ink, opacity = 1, width = n) => {
    ctx.globalAlpha = opacity * alpha;
    ctx.fillStyle = ink;
    ctx.fillRect(Math.round(2 * x) / 2, Math.round(2 * y) / 2, width, n);
  };
  function spark(x, y, amount) {
    if (amount <= 0.04) return;
    const d = amount > 0.7 ? 1.5 : 1;
    dot(x - d, y, d, '#e1bbff', amount, 3 * d);
    dot(x, y - d, d, '#e1bbff', amount);
    dot(x, y + d, d, '#e1bbff', amount);
    dot(x, y, d, '#ffffff', amount);
  }
  const fadeLeft = 1 - softStep(t, 0.03, 0.49),
    fadeRight = softStep(t, 0.51, 0.97);
  const touchdown = (time) => {
    const fall = -3.5 * (1 - softStep(time, 0, 135));
    const squash = Math.sin(Math.PI * phase(time, 135, 270));
    return { fall, squash };
  };
  const landing = [touchdown(ms), touchdown(ms - 1860)];
  for (const [side, strength] of [fadeLeft, fadeRight].entries()) {
    if (strength === 0) continue;
    const x = 22 + 44 * side;
    const g = ctx.createRadialGradient(x, 20, 0, x, 20, 21);
    g.addColorStop(0, '#de91ff98');
    g.addColorStop(0.66, '#ce85ff54');
    g.addColorStop(1, '#b056ff00');
    ctx.fillStyle = g;
    ctx.globalAlpha = alpha * strength;
    ctx.fillRect(x - 21, 0, 42, 41);
    dot(x - 13, art.base, 1.5, '#301557', strength * 0.75, 26);
    dot(x - 10, art.base + 1.5, 1, '#ac73ff', strength * 0.42, 20);
  }
  const fixed = [];
  for (const p of art.flight) {
    const u = phase(t, p.start, p.end);
    if (u === 0 || u === 1) {
      const dt = u === 0 ? p.start - t : t - p.end;
      const { x, y, ink } = u === 0 ? p.from : p.to;
      const { fall, squash } = landing[u];
      const compress = squash;
      // Snap shared pixel boundaries together as the paw flattens under its weight.
      const edgeX = (column) =>
        Math.round(2 * (column + (column - 15) * compress * softStep(y, 14, 30) * 0.1)) / 2;
      const edgeY = (row) => Math.round(2 * (row + fall + (art.base - row) * compress * 0.16)) / 2;
      const col = dt < 0.017 ? '#fffaff' : dt < 0.035 ? '#edbfff' : ink;
      fixed.push([
        6 + 44 * u + edgeX(x),
        edgeY(y),
        edgeY(y + 2) - edgeY(y),
        col,
        1,
        edgeX(x + 2) - edgeX(x),
      ]);
      continue;
    }
    const a = u + p.curve * u * (1 - u);
    const x = 6 + p.from.x + (44 + p.to.x - p.from.x) * a;
    const wave = 4 * u * (1 - u);
    const y0 = p.from.y + (p.to.y - p.from.y) * u;
    const y = y0 + (p.lane - y0) * wave + p.twist * Math.sin(Math.PI * 2 * u) * wave;
    const n = u < 0.06 || u > 0.94 ? 1.5 : p.size;
    if (p.tail) {
      dot(x - 3.5, y, 0.75, p.tint, 0.2);
      dot(x - 1.6, y, 1, p.tint, 0.45);
    }
    dot(x - 0.5, y - 0.5, n + 1, p.tint, 0.095);
    dot(x, y, n, p.tint);
  }
  for (const args of fixed) dot(...args);
  spark(39, 7, 0.95 * fadeLeft);
  spark(79, 7, 0.85 * fadeRight);
  spark(49, 26, 0.76 * softStep(t, 0.96, 1.06) * (1 - softStep(t, 1.21, 1.4)));
  ctx.restore();
}
// Each popup redraw creates a new Hop button.
function bindHopHover(target) {
  if (!target) return;
  const canvas = target.querySelector('canvas') || target;
  const idle = 510,
    landed = 2300;
  let frame = 0;
  function reset() {
    cancelAnimationFrame(frame);
    frame = 0;
    pawFrame(canvas, idle);
  }
  pawFrame(canvas, idle);
  if (target.closest('.hero.paused')) return;
  target.addEventListener('pointerenter', (event) => {
    if (event.pointerType !== 'mouse' || still.matches || document.hidden) return;
    const startTime = performance.now();
    function step(now) {
      if (!target.isConnected) return;
      if (document.hidden || still.matches || !target.matches(':hover')) return reset();
      const time = Math.min(landed, idle + now - startTime);
      pawFrame(canvas, time);
      frame = time < landed ? requestAnimationFrame(step) : 0;
    }
    frame = requestAnimationFrame(step);
  });
  target.addEventListener('pointerleave', reset);
  target.addEventListener('pointercancel', reset);
}
