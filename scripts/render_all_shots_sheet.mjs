#!/usr/bin/env node
// Fast 12-shot mid-frame renderer for Vision Art Director iteration (~18s on Apple Metal M4).
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";

const ROOT = process.cwd();
const REMOTION_TMP = path.join(ROOT, "tmp", "remotion-tmp");
fs.mkdirSync(REMOTION_TMP, { recursive: true });
process.env.REMOTION_TMP = process.env.TMPDIR = process.env.TEMP = process.env.TMP = REMOTION_TMP;

const { bundle } = await import("@remotion/bundler");
const { renderStill, selectComposition } = await import("@remotion/renderer");

const MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browserExecutable = fs.existsSync(MAC_CHROME) ? MAC_CHROME : undefined;
const epPath = path.resolve(process.argv[2] || "src/data/episode.json");
const outPath = path.resolve(process.argv[3] || "tmp/critic_sheet.jpg");
const episode = JSON.parse(fs.readFileSync(epPath, "utf8"));
const shots = episode.shots || [];

const stillsDir = path.join(ROOT, "tmp", "critic_frames");
fs.mkdirSync(stillsDir, { recursive: true });

function purgeBundles() {
  if (!fs.existsSync(REMOTION_TMP)) return;
  for (const n of fs.readdirSync(REMOTION_TMP)) {
    if (n.startsWith("remotion-webpack-bundle-")) fs.rmSync(path.join(REMOTION_TMP, n), { recursive: true, force: true });
  }
}

try {
  const serveUrl = await bundle({ entryPoint: path.resolve("src/index.ts"), publicDir: path.resolve("public") });
  const comp = await selectComposition({
    serveUrl, id: "TownShort", inputProps: { episode }, browserExecutable, chromiumOptions: { gl: "angle" },
  });

  const files = [];
  for (let i = 0; i < shots.length; i++) {
    const s = shots[i];
    const mid = Math.round((s.start_frame + s.end_frame) / 2);
    const fpath = path.join(stillsDir, `s${String(i + 1).padStart(2, "0")}.jpg`);
    await renderStill({
      composition: comp, serveUrl, frame: mid, output: fpath, imageFormat: "jpeg", jpegQuality: 90,
      scale: 0.35, inputProps: { episode }, browserExecutable, chromiumOptions: { gl: "angle" },
    });
    files.push(fpath);
  }

  const cols = shots.length >= 10 ? 4 : 3;
  const rows = Math.ceil(files.length / cols);
  while (files.length < cols * rows) {
    const pad = path.join(stillsDir, `pad_${files.length}.jpg`);
    execFileSync("ffmpeg", ["-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=378x672:d=0.1", "-vframes", "1", pad]);
    files.push(pad);
  }
  const inputs = files.flatMap((f) => ["-i", f]);
  const parts = [];
  const rTags = [];
  for (let r = 0; r < rows; r++) {
    const rowIn = [];
    for (let c = 0; c < cols; c++) rowIn.push(`[${r * cols + c}:v]`);
    parts.push(`${rowIn.join("")}hstack=inputs=${cols}[r${r}]`);
    rTags.push(`[r${r}]`);
  }
  parts.push(`${rTags.join("")}vstack=inputs=${rows}[out]`);
  execFileSync("ffmpeg", ["-y", "-v", "error", ...inputs, "-filter_complex", parts.join(";"), "-map", "[out]", "-q:v", "3", outPath]);
  console.log(`Rendered ${shots.length}-shot Vision sheet: ${outPath}`);
} finally {
  purgeBundles();
}
