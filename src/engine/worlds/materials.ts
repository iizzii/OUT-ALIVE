import * as THREE from "three";

const texCache = new Map<string, THREE.CanvasTexture>();
const geoCache = new Map<string, THREE.BufferGeometry>();

function seededRand(seed: number): () => number {
  let s = seed | 0;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function getCanvasTex(
  key: string,
  w: number,
  h: number,
  draw: (ctx: CanvasRenderingContext2D, w: number, h: number) => void,
  repeatX = 1,
  repeatY = 1,
  isColor = true
): THREE.CanvasTexture {
  const fullKey = `${key}|${w}x${h}|${repeatX}x${repeatY}`;
  const hit = texCache.get(fullKey);
  if (hit) return hit;

  const cv = document.createElement("canvas");
  cv.width = w;
  cv.height = h;
  const ctx = cv.getContext("2d")!;
  draw(ctx, w, h);

  const tex = new THREE.CanvasTexture(cv);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeatX, repeatY);
  if (isColor) tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  tex.needsUpdate = true;
  texCache.set(fullKey, tex);
  return tex;
}

/** Smooth bevelled box centered at (0,0,0) for chunky stylized Roblox 3D silhouettes. */
export function makeBevelBoxGeometry(
  w: number,
  h: number,
  d: number,
  bevel = 0.035
): THREE.BufferGeometry {
  const b = Math.min(bevel, w * 0.22, h * 0.22, d * 0.22);
  const key = `bbox|${w.toFixed(3)}|${h.toFixed(3)}|${d.toFixed(3)}|${b.toFixed(3)}`;
  const hit = geoCache.get(key);
  if (hit) return hit;

  const iw = Math.max(0.002, w - 2 * b);
  const ih = Math.max(0.002, h - 2 * b);
  const id = Math.max(0.002, d - 2 * b);

  const shape = new THREE.Shape();
  const hw = iw / 2;
  const hh = ih / 2;
  shape.moveTo(-hw, -hh);
  shape.lineTo(hw, -hh);
  shape.lineTo(hw, hh);
  shape.lineTo(-hw, hh);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: id,
    bevelEnabled: true,
    bevelSegments: 2,
    steps: 1,
    bevelSize: b,
    bevelThickness: b,
  });
  geo.center();
  geo.computeVertexNormals();
  geoCache.set(key, geo);
  return geo;
}

/** Classic rounded Roblox head geometry (soft vertical cylinder-cube hybrid). */
export function makeRobloxHeadGeometry(size = 0.68): THREE.BufferGeometry {
  const key = `rhead|${size.toFixed(3)}`;
  const hit = geoCache.get(key);
  if (hit) return hit;

  const r = size * 0.5;
  const shape = new THREE.Shape();
  const cr = size * 0.24;
  shape.moveTo(-r + cr, -r);
  shape.lineTo(r - cr, -r);
  shape.quadraticCurveTo(r, -r, r, -r + cr);
  shape.lineTo(r, r - cr);
  shape.quadraticCurveTo(r, r, r - cr, r);
  shape.lineTo(-r + cr, r);
  shape.quadraticCurveTo(-r, r, -r, r - cr);
  shape.lineTo(-r, -r + cr);
  shape.quadraticCurveTo(-r, -r, -r + cr, -r);

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: size * 0.72,
    bevelEnabled: true,
    bevelSegments: 4,
    steps: 1,
    bevelSize: size * 0.14,
    bevelThickness: size * 0.14,
  });
  geo.center();
  geo.computeVertexNormals();
  geoCache.set(key, geo);
  return geo;
}

export function makeStudTexture(baseHex: string, repeatX = 4, repeatY = 4): THREE.CanvasTexture {
  return getCanvasTex(
    `stud|${baseHex}`,
    256,
    256,
    (ctx, w, h) => {
      ctx.fillStyle = baseHex;
      ctx.fillRect(0, 0, w, h);
      const cell = 64;
      for (let y = 0; y < h; y += cell) {
        for (let x = 0; x < w; x += cell) {
          ctx.strokeStyle = "rgba(0,0,0,0.09)";
          ctx.lineWidth = 2;
          ctx.strokeRect(x + 1, y + 1, cell - 2, cell - 2);
          ctx.beginPath();
          ctx.arc(x + cell / 2, y + cell / 2, cell * 0.22, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(255,255,255,0.06)";
          ctx.fill();
          ctx.strokeStyle = "rgba(0,0,0,0.12)";
          ctx.lineWidth = 2.5;
          ctx.stroke();
        }
      }
    },
    repeatX,
    repeatY
  );
}

export function makeAsphaltTexture(repeatX = 1, repeatY = 8): THREE.CanvasTexture {
  return getCanvasTex(
    "asphalt_wet",
    512,
    512,
    (ctx, w, h) => {
      ctx.fillStyle = "#1a1e26";
      ctx.fillRect(0, 0, w, h);
      const rng = seededRand(42);
      for (let i = 0; i < 6500; i++) {
        const x = rng() * w;
        const y = rng() * h;
        const v = Math.floor(20 + rng() * 28);
        ctx.fillStyle = `rgba(${v},${v + 3},${v + 8},0.45)`;
        ctx.fillRect(x, y, 2.5, 2.5);
      }
      // Subtle damp sheen patches
      for (let i = 0; i < 16; i++) {
        const gx = rng() * w;
        const gy = rng() * h;
        const rad = 30 + rng() * 70;
        const grad = ctx.createRadialGradient(gx, gy, 2, gx, gy, rad);
        grad.addColorStop(0, "rgba(110,130,165,0.10)");
        grad.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = grad;
        ctx.fillRect(gx - rad, gy - rad, rad * 2, rad * 2);
      }
      // Curb shadows
      ctx.fillStyle = "rgba(0,0,0,0.35)";
      ctx.fillRect(0, 0, 26, h);
      ctx.fillRect(w - 26, 0, 26, h);
      // Weathered yellow center dashes
      ctx.fillStyle = "#c99b32";
      ctx.globalAlpha = 0.72;
      ctx.fillRect(w / 2 - 7, 30, 14, 150);
      ctx.fillRect(w / 2 - 7, 290, 14, 150);
      ctx.globalAlpha = 1;
    },
    repeatX,
    repeatY
  );
}

export function makeClapboardTexture(baseHex: string, repeatX = 2, repeatY = 2): THREE.CanvasTexture {
  return getCanvasTex(
    `clapboard|${baseHex}`,
    256,
    256,
    (ctx, w, h) => {
      ctx.fillStyle = baseHex;
      ctx.fillRect(0, 0, w, h);
      const planks = 8;
      const ph = h / planks;
      const rng = seededRand(baseHex.charCodeAt(1) + 77);
      for (let i = 0; i < planks; i++) {
        const y = i * ph;
        const shade = (rng() - 0.5) * 14;
        ctx.fillStyle = shade > 0 ? `rgba(255,255,255,${shade / 255})` : `rgba(0,0,0,${-shade / 255})`;
        ctx.fillRect(0, y, w, ph);
        const grad = ctx.createLinearGradient(0, y, 0, y + ph);
        grad.addColorStop(0, "rgba(255,255,255,0.06)");
        grad.addColorStop(0.84, "rgba(0,0,0,0)");
        grad.addColorStop(1, "rgba(0,0,0,0.38)");
        ctx.fillStyle = grad;
        ctx.fillRect(0, y, w, ph);
      }
    },
    repeatX,
    repeatY
  );
}

export function makeWoodPlankTexture(baseHex = "#4f3727", repeatX = 3, repeatY = 3): THREE.CanvasTexture {
  return getCanvasTex(
    `wood|${baseHex}`,
    256,
    256,
    (ctx, w, h) => {
      ctx.fillStyle = baseHex;
      ctx.fillRect(0, 0, w, h);
      const rng = seededRand(99);
      const rows = 6;
      const rh = h / rows;
      for (let r = 0; r < rows; r++) {
        const y = r * rh;
        ctx.fillStyle = `rgba(0,0,0,${0.05 + rng() * 0.12})`;
        ctx.fillRect(0, y, w, rh);
        ctx.fillStyle = "rgba(0,0,0,0.36)";
        ctx.fillRect(0, y, w, 2);
        const jointX = Math.floor(rng() * w);
        ctx.fillRect(jointX, y, 2, rh);
        for (let g = 0; g < 6; g++) {
          ctx.fillStyle = "rgba(255,220,180,0.035)";
          ctx.fillRect(0, y + rng() * rh, w, 1.5);
        }
      }
    },
    repeatX,
    repeatY
  );
}

export function makeWallpaperTexture(baseHex = "#2a2b34", stripeHex = "#20212a", repeatX = 4, repeatY = 2): THREE.CanvasTexture {
  return getCanvasTex(
    `wallpaper|${baseHex}|${stripeHex}`,
    256,
    256,
    (ctx, w, h) => {
      ctx.fillStyle = baseHex;
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = stripeHex;
      for (let x = 0; x < w; x += 32) {
        ctx.fillRect(x, 0, 14, h);
      }
      // Subtle top/bottom ambient vignette
      const grad = ctx.createLinearGradient(0, 0, 0, h);
      grad.addColorStop(0, "rgba(0,0,0,0.34)");
      grad.addColorStop(0.5, "rgba(0,0,0,0)");
      grad.addColorStop(1, "rgba(0,0,0,0.42)");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, w, h);
    },
    repeatX,
    repeatY
  );
}

export function makeBrickTexture(baseHex = "#783c34", repeatX = 4, repeatY = 4): THREE.CanvasTexture {
  return getCanvasTex(
    `brick_v2|${baseHex}`,
    512,
    512,
    (ctx, w, h) => {
      ctx.fillStyle = "#262124";
      ctx.fillRect(0, 0, w, h);
      const rng = seededRand(314);
      const rows = 10;
      const cols = 5;
      const rh = h / rows;
      const cw = w / cols;
      for (let r = 0; r < rows; r++) {
        const off = (r % 2) * (cw / 2);
        for (let c = -1; c <= cols; c++) {
          const x = c * cw + off;
          const y = r * rh;
          ctx.fillStyle = baseHex;
          ctx.fillRect(x + 4, y + 4, cw - 8, rh - 8);
          const v = (rng() - 0.5) * 0.28;
          ctx.fillStyle = v > 0 ? `rgba(255,230,200,${v})` : `rgba(10,5,5,${-v})`;
          ctx.fillRect(x + 4, y + 4, cw - 8, rh - 8);
          // Crisp top highlight & bottom mortar shadow for real 3D relief
          ctx.fillStyle = "rgba(255,240,220,0.14)";
          ctx.fillRect(x + 4, y + 4, cw - 8, 4);
          ctx.fillStyle = "rgba(0,0,0,0.34)";
          ctx.fillRect(x + 4, y + rh - 8, cw - 8, 4);
        }
      }
    },
    repeatX,
    repeatY
  );
}

export function makeBrickBumpTexture(repeatX = 4, repeatY = 4): THREE.CanvasTexture {
  return getCanvasTex(
    "brick_bump_v1",
    512,
    512,
    (ctx, w, h) => {
      ctx.fillStyle = "#181818"; // recessed mortar lines
      ctx.fillRect(0, 0, w, h);
      const rng = seededRand(314);
      const rows = 10;
      const cols = 5;
      const rh = h / rows;
      const cw = w / cols;
      for (let r = 0; r < rows; r++) {
        const off = (r % 2) * (cw / 2);
        for (let c = -1; c <= cols; c++) {
          const x = c * cw + off;
          const y = r * rh;
          const v = Math.floor(195 + rng() * 55);
          ctx.fillStyle = `rgb(${v},${v},${v})`;
          ctx.fillRect(x + 5, y + 5, cw - 10, rh - 10);
        }
      }
    },
    repeatX,
    repeatY,
    false
  );
}

export function makeSoftContactShadowTexture(): THREE.CanvasTexture {
  return getCanvasTex(
    "soft_contact_shadow_v1",
    128,
    128,
    (ctx, w, h) => {
      ctx.clearRect(0, 0, w, h);
      const g = ctx.createRadialGradient(w / 2, h / 2, 4, w / 2, h / 2, w * 0.48);
      g.addColorStop(0, "rgba(0,0,0,0.85)");
      g.addColorStop(0.45, "rgba(0,0,0,0.48)");
      g.addColorStop(0.8, "rgba(0,0,0,0.14)");
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, w, h);
    },
    1,
    1,
    false
  );
}

export function makeFurBumpTexture(): THREE.CanvasTexture {
  return getCanvasTex(
    "fur_bump_v1",
    256,
    256,
    (ctx, w, h) => {
      ctx.fillStyle = "#808080";
      ctx.fillRect(0, 0, w, h);
      const rng = seededRand(881);
      // Soft vertical wavy wool/beard strands for realistic plush fur relief
      for (let i = 0; i < 1600; i++) {
        const x = rng() * w;
        const y = rng() * h;
        const len = 10 + rng() * 24;
        const v = Math.floor(90 + rng() * 145);
        ctx.strokeStyle = `rgba(${v},${v},${v},0.42)`;
        ctx.lineWidth = 1.6 + rng() * 1.4;
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.quadraticCurveTo(x + (rng() - 0.5) * 6, y + len * 0.5, x + (rng() - 0.5) * 4, y + len);
        ctx.stroke();
      }
    },
    2,
    2,
    false
  );
}

export function makeVolumetricBeamTexture(): THREE.CanvasTexture {
  return getCanvasTex(
    "vol_beam_v1",
    128,
    256,
    (ctx, w, h) => {
      ctx.clearRect(0, 0, w, h);
      // Soft horizontal bell-curve & vertical top-to-bottom fade (ZERO hard edges!)
      const vg = ctx.createLinearGradient(0, 0, 0, h);
      vg.addColorStop(0.0, "rgba(255,255,255,0.0)");
      vg.addColorStop(0.15, "rgba(255,255,255,0.85)");
      vg.addColorStop(0.65, "rgba(255,255,255,0.38)");
      vg.addColorStop(1.0, "rgba(255,255,255,0.0)");
      ctx.fillStyle = vg;
      ctx.fillRect(0, 0, w, h);

      ctx.globalCompositeOperation = "destination-in";
      const hg = ctx.createLinearGradient(0, 0, w, 0);
      hg.addColorStop(0.0, "rgba(0,0,0,0)");
      hg.addColorStop(0.25, "rgba(0,0,0,0.75)");
      hg.addColorStop(0.5, "rgba(0,0,0,1.0)");
      hg.addColorStop(0.75, "rgba(0,0,0,0.75)");
      hg.addColorStop(1.0, "rgba(0,0,0,0)");
      ctx.fillStyle = hg;
      ctx.fillRect(0, 0, w, h);
      ctx.globalCompositeOperation = "source-over";
    },
    1,
    1,
    true
  );
}

export function makeWindowGlowTexture(warmColor = "#ffbe6b"): THREE.CanvasTexture {
  return getCanvasTex(
    `winglow|${warmColor}`,
    256,
    256,
    (ctx, w, h) => {
      const grad = ctx.createRadialGradient(w * 0.5, h * 0.55, 10, w * 0.5, h * 0.5, w * 0.72);
      grad.addColorStop(0, "#fff5db");
      grad.addColorStop(0.45, warmColor);
      grad.addColorStop(1, "#6b3e1b");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, w, h);
      // Subtle curtain drapes on edges
      ctx.fillStyle = "rgba(32,20,16,0.42)";
      ctx.fillRect(0, 0, 34, h);
      ctx.fillRect(w - 34, 0, 34, h);
      // Dark wooden window muntins
      ctx.fillStyle = "#1a171c";
      ctx.fillRect(0, 0, w, 14);
      ctx.fillRect(0, h - 14, w, 14);
      ctx.fillRect(0, 0, 14, h);
      ctx.fillRect(w - 14, 0, 14, h);
      ctx.fillRect(w / 2 - 6, 0, 12, h);
      ctx.fillRect(0, h / 2 - 6, w, 12);
    },
    1,
    1
  );
}

export function makeDoorPanelTexture(baseHex: string, recessHex: string): THREE.CanvasTexture {
  return getCanvasTex(
    `door_v2|${baseHex}|${recessHex}`,
    512,
    1024,
    (ctx, w, h) => {
      ctx.fillStyle = baseHex;
      ctx.fillRect(0, 0, w, h);
      // Rich fine vertical woodgrain streaks
      const rng = seededRand(baseHex.charCodeAt(2) + 19);
      for (let i = 0; i < 320; i++) {
        ctx.fillStyle = rng() > 0.5 ? "rgba(0,0,0,0.08)" : "rgba(255,225,190,0.04)";
        ctx.fillRect(rng() * w, 0, 2 + rng() * 3, h);
      }
      // Subtle top/bottom ambient occlusion gradient
      const ao = ctx.createLinearGradient(0, 0, 0, h);
      ao.addColorStop(0, "rgba(0,0,0,0.22)");
      ao.addColorStop(0.5, "rgba(0,0,0,0)");
      ao.addColorStop(1, "rgba(0,0,0,0.34)");
      ctx.fillStyle = ao;
      ctx.fillRect(0, 0, w, h);

      // Crisp 6-panel Shaker/Victorian carved wood molding
      const panels = [
        [56, 62, 174, 230],
        [282, 62, 174, 230],
        [56, 336, 174, 290],
        [282, 336, 174, 290],
        [56, 672, 174, 274],
        [282, 672, 174, 274],
      ];
      for (const [x, y, pw, ph] of panels) {
        // Outer shadow bevel
        ctx.fillStyle = "rgba(0,0,0,0.52)";
        ctx.fillRect(x - 6, y - 6, pw + 12, ph + 12);
        // Inner recessed panel
        ctx.fillStyle = recessHex;
        ctx.fillRect(x, y, pw, ph);
        // Crisp inner bevel highlight & drop shadow
        ctx.strokeStyle = "rgba(255,235,210,0.16)";
        ctx.lineWidth = 4;
        ctx.strokeRect(x + 8, y + 8, pw - 16, ph - 16);
        ctx.strokeStyle = "rgba(0,0,0,0.55)";
        ctx.lineWidth = 6;
        ctx.strokeRect(x, y, pw, ph);
      }
      ctx.strokeStyle = "rgba(0,0,0,0.48)";
      ctx.lineWidth = 14;
      ctx.strokeRect(0, 0, w, h);
    },
    1,
    1
  );
}

export function makeSignTexture(headline: string, subline: string): THREE.CanvasTexture {
  return getCanvasTex(
    `sign|${headline}|${subline}`,
    512,
    256,
    (ctx, w, h) => {
      ctx.fillStyle = "#e6dfd1";
      ctx.fillRect(0, 0, w, h);
      // Weathered speckles
      const rng = seededRand(headline.length * 37);
      for (let i = 0; i < 400; i++) {
        ctx.fillStyle = `rgba(40,35,28,${rng() * 0.16})`;
        ctx.fillRect(rng() * w, rng() * h, 4, 4);
      }
      ctx.strokeStyle = "#22242b";
      ctx.lineWidth = 14;
      ctx.strokeRect(12, 12, w - 24, h - 24);
      ctx.fillStyle = "#1b1d24";
      ctx.font = "900 34px system-ui, -apple-system, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(headline.toUpperCase().slice(0, 26), w / 2, 96);
      ctx.fillStyle = "#8f1d24";
      ctx.font = "800 28px system-ui, -apple-system, sans-serif";
      ctx.fillText(subline.toUpperCase().slice(0, 32), w / 2, 168);
    },
    1,
    1
  );
}

export function makeDigitalClockTexture(timeStr: string): THREE.CanvasTexture {
  return getCanvasTex(
    `clock|${timeStr}`,
    256,
    128,
    (ctx, w, h) => {
      ctx.fillStyle = "#09080c";
      ctx.fillRect(0, 0, w, h);
      ctx.strokeStyle = "#25232e";
      ctx.lineWidth = 8;
      ctx.strokeRect(4, 4, w - 8, h - 8);
      ctx.shadowColor = "#ff2233";
      ctx.shadowBlur = 18;
      ctx.fillStyle = "#ff3b47";
      ctx.font = "900 66px monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(timeStr.slice(0, 5), w / 2, h / 2 + 4);
      ctx.shadowBlur = 0;
    },
    1,
    1
  );
}
