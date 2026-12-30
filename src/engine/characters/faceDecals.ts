import * as THREE from "three";
import type { FaceExpression } from "../../schema/town_episode.schema";

const faceCache = new Map<string, THREE.CanvasTexture>();

/**
 * Authentic Iconic Viral Roblox Catalog Face Decals (matching top "In This Town" Shorts).
 * Clean, high-appeal minimalist vector geometry: glossy oval eyes placed cleanly at mid-lower face,
 * crisp single catchlights, expressive classic eyebrows & mouths. ZERO muddy smudges or off-brand blobs.
 */
export function getFaceTexture(
  expression: FaceExpression,
  blink: boolean,
  mouthOpen: 0 | 1 | 2
): THREE.CanvasTexture {
  const key = `v4_roblox|${expression}|${blink ? 1 : 0}|${mouthOpen}`;
  const hit = faceCache.get(key);
  if (hit) return hit;

  const cv = document.createElement("canvas");
  cv.width = 1024;
  cv.height = 1024;
  const ctx = cv.getContext("2d")!;
  ctx.clearRect(0, 0, 1024, 1024);
  ctx.scale(2, 2);

  // Subtle dread upper-brow shadow ONLY for sinister entities (classic Roblox horror aesthetic)
  if (expression === "hollow_shadow") {
    const grad = ctx.createLinearGradient(0, 40, 0, 340);
    grad.addColorStop(0, "rgba(4,5,12,0.96)");
    grad.addColorStop(0.65, "rgba(6,8,18,0.82)");
    grad.addColorStop(1, "rgba(6,8,18,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 512, 340);
  } else if (expression === "unsettling_santa") {
    const grad = ctx.createLinearGradient(0, 45, 0, 315);
    grad.addColorStop(0, "rgba(8,10,20,0.84)");
    grad.addColorStop(0.58, "rgba(10,12,24,0.52)");
    grad.addColorStop(1, "rgba(10,12,24,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 45, 512, 270);
  } else if (expression === "skeletal_santa") {
    const boneGrad = ctx.createRadialGradient(256, 250, 30, 256, 260, 240);
    boneGrad.addColorStop(0, "rgba(235,240,248,0.92)");
    boneGrad.addColorStop(0.65, "rgba(182,192,212,0.78)");
    boneGrad.addColorStop(1, "rgba(35,40,60,0.85)");
    ctx.fillStyle = boneGrad;
    ctx.fillRect(0, 0, 512, 512);
    for (const side of [-1, 1]) {
      const cx = 256 + side * 124;
      const cg = ctx.createRadialGradient(cx, 336, 8, cx, 336, 62);
      cg.addColorStop(0, "rgba(14,16,28,0.78)");
      cg.addColorStop(1, "rgba(14,16,28,0)");
      ctx.fillStyle = cg;
      ctx.fillRect(cx - 65, 270, 130, 135);
    }
    ctx.fillStyle = "#090a12";
    ctx.beginPath();
    ctx.moveTo(256, 286);
    ctx.lineTo(240, 326);
    ctx.lineTo(252, 320);
    ctx.lineTo(256, 326);
    ctx.lineTo(260, 320);
    ctx.lineTo(272, 326);
    ctx.closePath();
    ctx.fill();
  }

  const lx = 186;
  const rx = 326;
  const ey = 262;

  // --- EYES ---
  if (
    expression === "sleeping" ||
    (blink &&
      expression !== "wide_eyed_dread" &&
      expression !== "shocked" &&
      expression !== "hollow_shadow" &&
      expression !== "unsettling_santa")
  ) {
    ctx.strokeStyle = "#111217";
    ctx.lineWidth = 14;
    ctx.lineCap = "round";
    for (const x of [lx, rx]) {
      ctx.beginPath();
      ctx.arc(x, ey + 10, 24, Math.PI * 1.12, Math.PI * 1.88, true);
      ctx.stroke();
    }
  } else if (expression === "hollow_shadow") {
    for (const x of [lx, rx]) {
      ctx.fillStyle = "#030408";
      ctx.beginPath();
      ctx.ellipse(x, ey, 30, 38, 0, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (expression === "skeletal_santa") {
    // Deep sunken obsidian eye sockets with eerie cold pinpoint glints!
    for (const x of [lx, rx]) {
      const sg = ctx.createRadialGradient(x, ey, 16, x, ey, 58);
      sg.addColorStop(0, "rgba(4,5,10,0.98)");
      sg.addColorStop(0.6, "rgba(10,12,22,0.85)");
      sg.addColorStop(1, "rgba(10,12,22,0)");
      ctx.fillStyle = sg;
      ctx.beginPath();
      ctx.ellipse(x, ey, 56, 52, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#020306";
      ctx.beginPath();
      ctx.ellipse(x, ey + 2, 36, 38, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(x, ey + 2, 7.5, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.strokeStyle = "#f2f5fa";
    ctx.lineWidth = 18;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(lx - 42, ey - 42);
    ctx.lineTo(lx + 30, ey - 22);
    ctx.moveTo(rx + 42, ey - 42);
    ctx.lineTo(rx - 30, ey - 22);
    ctx.stroke();
  } else if (expression === "unsettling_santa") {
    // Iconic viral Roblox horror Santa: dark shadowed eye hollows + tiny eerie pinpoint white glints + thick arched white brows
    for (const x of [lx, rx]) {
      ctx.fillStyle = "#070810";
      ctx.beginPath();
      ctx.ellipse(x, ey + 2, 26, 22, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#e8f3ff";
      ctx.beginPath();
      ctx.arc(x, ey + 1, 6.5, 0, Math.PI * 2);
      ctx.fill();
    }
    // Thick fierce snow-white brows
    ctx.strokeStyle = "#f2f5fa";
    ctx.lineWidth = 22;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(lx - 38, ey - 32);
    ctx.lineTo(lx + 26, ey - 14);
    ctx.moveTo(rx + 38, ey - 32);
    ctx.lineTo(rx - 26, ey - 14);
    ctx.stroke();
  } else if (expression === "wide_eyed_dread" || expression === "shocked") {
    // Expressive Roblox dread/fear eyes (clean crisp sclera, terrified contracted pupil + bright catchlight — NOT goofy meme!)
    for (const x of [lx, rx]) {
      ctx.fillStyle = "#f7f9fc";
      ctx.strokeStyle = "#101116";
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.ellipse(x, ey, 28, 36, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      const pr = expression === "wide_eyed_dread" ? 9.5 : 11.5;
      ctx.fillStyle = "#0c0d14";
      ctx.beginPath();
      ctx.arc(x, ey + 3, pr, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(x - 4.5, ey - 5, 4.5, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (expression === "blank_doorman") {
    for (const x of [lx, rx]) {
      ctx.fillStyle = "#0e1017";
      ctx.beginPath();
      ctx.ellipse(x, ey, 22, 30, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(x - 5, ey - 9, 6.5, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (expression === "crying") {
    // Classic glossy Roblox eyes with clean luminous teardrop shimmer (NO cartoon blue tubes!)
    for (const x of [lx, rx]) {
      ctx.fillStyle = "#111218";
      ctx.beginPath();
      ctx.ellipse(x, ey + 2, 22, 31, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(x - 6, ey - 10, 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(x + 7, ey + 11, 4.5, 0, Math.PI * 2);
      ctx.fill();
      // Subtle watery lower sheen
      ctx.strokeStyle = "rgba(180, 225, 255, 0.85)";
      ctx.lineWidth = 6;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.arc(x, ey + 7, 25, Math.PI * 0.2, Math.PI * 0.8);
      ctx.stroke();
    }
  } else {
    // Iconic Classic Roblox Glossy Oval Eyes with crisp bright dual catchlights (lively & expressive!)
    const lookDx = expression === "suspicious" ? 8 : 0;
    for (const x of [lx, rx]) {
      ctx.fillStyle = "#101117";
      ctx.beginPath();
      ctx.ellipse(x + lookDx, ey, 23, 33, 0, 0, Math.PI * 2);
      ctx.fill();
      // Large bright primary Roblox specular catchlight
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(x + lookDx - 6.5, ey - 11.5, 9.5, 0, Math.PI * 2);
      ctx.fill();
      // Subtle lower secondary sparkle
      ctx.fillStyle = "rgba(255,255,255,0.85)";
      ctx.beginPath();
      ctx.arc(x + lookDx + 6.5, ey + 11, 4.5, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // --- EXPRESSIVE CLASSIC ROBLOX EYEBROWS (bold & unmistakable on mobile screens!) ---
  if (
    expression !== "hollow_shadow" &&
    expression !== "unsettling_santa" &&
    expression !== "skeletal_santa" &&
    expression !== "blank_doorman"
  ) {
    ctx.strokeStyle = "#0e1016";
    ctx.lineWidth = 14;
    ctx.lineCap = "round";

    if (expression === "uneasy" || expression === "crying") {
      ctx.beginPath();
      ctx.moveTo(lx - 34, ey - 40);
      ctx.quadraticCurveTo(lx - 2, ey - 52, lx + 28, ey - 68);
      ctx.moveTo(rx + 34, ey - 40);
      ctx.quadraticCurveTo(rx + 2, ey - 52, rx - 28, ey - 68);
      ctx.stroke();
    } else if (expression === "wide_eyed_dread") {
      ctx.beginPath();
      ctx.moveTo(lx - 36, ey - 50);
      ctx.quadraticCurveTo(lx - 2, ey - 66, lx + 30, ey - 80);
      ctx.moveTo(rx + 36, ey - 50);
      ctx.quadraticCurveTo(rx + 2, ey - 66, rx - 30, ey - 80);
      ctx.stroke();
    } else if (expression === "shocked") {
      ctx.beginPath();
      ctx.moveTo(lx - 34, ey - 56);
      ctx.quadraticCurveTo(lx, ey - 86, lx + 30, ey - 62);
      ctx.moveTo(rx - 30, ey - 62);
      ctx.quadraticCurveTo(rx, ey - 86, rx + 34, ey - 56);
      ctx.stroke();
      // Subtle stylized viral Roblox horror sweatdrop on temple
      ctx.fillStyle = "rgba(180, 224, 255, 0.88)";
      ctx.beginPath();
      ctx.moveTo(rx + 56, ey - 46);
      ctx.quadraticCurveTo(rx + 42, ey - 16, rx + 56, ey - 8);
      ctx.quadraticCurveTo(rx + 70, ey - 16, rx + 56, ey - 46);
      ctx.fill();
    } else if (expression === "suspicious") {
      ctx.beginPath();
      ctx.moveTo(lx - 34, ey - 48);
      ctx.lineTo(lx + 28, ey - 30);
      ctx.moveTo(rx - 26, ey - 56);
      ctx.lineTo(rx + 34, ey - 48);
      ctx.stroke();
    } else if (expression === "eerie_smile") {
      ctx.beginPath();
      ctx.moveTo(lx - 30, ey - 50);
      ctx.quadraticCurveTo(lx, ey - 64, lx + 26, ey - 48);
      ctx.moveTo(rx - 26, ey - 48);
      ctx.quadraticCurveTo(rx, ey - 64, rx + 30, ey - 50);
      ctx.stroke();
    } else if (expression === "deadpan") {
      ctx.beginPath();
      ctx.moveTo(lx - 26, ey - 48);
      ctx.lineTo(lx + 26, ey - 48);
      ctx.moveTo(rx - 26, ey - 48);
      ctx.lineTo(rx + 26, ey - 48);
      ctx.stroke();
    }
  }

  // --- CLASSIC ROBLOX MOUTH ---
  const my = 364;
  ctx.strokeStyle = "#111217";
  ctx.fillStyle = "#111217";
  ctx.lineWidth = 11;
  ctx.lineCap = "round";

  if (mouthOpen > 0 && expression !== "unsettling_santa" && expression !== "skeletal_santa") {
    const mh = mouthOpen === 2 ? 28 : 16;
    const mw = mouthOpen === 2 ? 36 : 26;
    ctx.beginPath();
    ctx.ellipse(256, my + 2, mw, mh, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#8f2232";
    ctx.beginPath();
    ctx.ellipse(256, my + mh * 0.35, mw * 0.5, mh * 0.36, 0, 0, Math.PI * 2);
    ctx.fill();
  } else if (expression === "eerie_smile" || expression === "blank_doorman") {
    ctx.beginPath();
    ctx.moveTo(176, my - 8);
    ctx.quadraticCurveTo(256, my + 52, 336, my - 8);
    ctx.stroke();
  } else if (expression === "skeletal_santa") {
    // Chilling wide hollow skeletal grin with stylized teeth
    ctx.fillStyle = "#05060b";
    ctx.beginPath();
    ctx.moveTo(156, my - 4);
    ctx.quadraticCurveTo(256, my + 78, 356, my - 4);
    ctx.quadraticCurveTo(256, my + 24, 156, my - 4);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "#e6ebf5";
    for (let tx = 188; tx <= 324; tx += 22) {
      ctx.fillRect(tx - 7, my + 6, 14, 24);
    }
    ctx.strokeStyle = "#07080f";
    ctx.lineWidth = 4;
    for (let tx = 188; tx <= 324; tx += 22) {
      ctx.beginPath();
      ctx.moveTo(tx + 7, my + 4);
      ctx.lineTo(tx + 7, my + 34);
      ctx.stroke();
    }
  } else if (expression === "unsettling_santa") {
    // Crisp sculpted white handlebar mustache + thin cold eerie grin
    ctx.fillStyle = "#f2f5fa";
    ctx.beginPath();
    ctx.ellipse(214, my - 18, 48, 16, -0.15, 0, Math.PI * 2);
    ctx.ellipse(298, my - 18, 48, 16, 0.15, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#0e1018";
    ctx.lineWidth = 9;
    ctx.beginPath();
    ctx.moveTo(206, my + 12);
    ctx.quadraticCurveTo(256, my + 38, 306, my + 12);
    ctx.stroke();
  } else if (expression === "shocked") {
    // Tense fearful open gasp (dramatic horror dread, NOT goofy O-meme!)
    ctx.fillStyle = "#1a0a0f";
    ctx.strokeStyle = "#111217";
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.moveTo(222, my + 16);
    ctx.quadraticCurveTo(256, my - 22, 290, my + 16);
    ctx.quadraticCurveTo(256, my + 24, 222, my + 16);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else if (expression === "wide_eyed_dread") {
    // Clean classic Roblox worried squiggle/frown
    ctx.beginPath();
    ctx.moveTo(212, my + 14);
    ctx.quadraticCurveTo(256, my - 14, 300, my + 14);
    ctx.stroke();
  } else if (expression === "uneasy" || expression === "crying") {
    ctx.lineWidth = 13;
    ctx.beginPath();
    ctx.moveTo(208, my + 16);
    ctx.quadraticCurveTo(256, my - 18, 304, my + 16);
    ctx.stroke();
  } else if (expression === "hollow_shadow") {
    ctx.strokeStyle = "#06070c";
    ctx.lineWidth = 9;
    ctx.beginPath();
    ctx.moveTo(196, my + 4);
    ctx.quadraticCurveTo(256, my + 28, 316, my + 4);
    ctx.stroke();
  } else {
    // Classic deadpan / subtle Roblox line mouth
    ctx.beginPath();
    ctx.moveTo(222, my + 2);
    ctx.quadraticCurveTo(256, my + 8, 290, my + 2);
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  tex.needsUpdate = true;
  faceCache.set(key, tex);
  return tex;
}
