#!/usr/bin/env node
// Renders a 9-frame (3x3) labeled QA contact sheet from src/data/episode.json on Apple Metal M4.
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
const browserExecutable =
  process.env.REMOTION_CHROME_EXECUTABLE || (fs.existsSync(MAC_CHROME) ? MAC_CHROME : undefined);

const outPath = path.resolve(process.argv[2] || "out/qa_contact_sheet.png");
const scale = Number(process.argv[3] || "0.42");
const count = Number(process.argv[4] || "9");
const episodePath = path.resolve("src/data/episode.json");
const episode = JSON.parse(fs.readFileSync(episodePath, "utf8"));

const shots = episode.shots || [];
const samples = [];
if (shots.length >= count) {
  for (let i = 0; i < count; i++) {
    const idx = Math.min(shots.length - 1, Math.round((i * (shots.length - 1)) / Math.max(1, count - 1)));
    const s = shots[idx];
    const mid = Math.round(s.start_frame + (s.end_frame - s.start_frame) * 0.55);
    samples.push({ frame: mid, label: `${s.id} ${s.set} ${s.camera}` });
  }
} else {
  for (let i = 0; i < count; i++) {
    const f = Math.round(((i + 0.5) / count) * (episode.duration_frames - 1));
    samples.push({ frame: f, label: `f${f}` });
  }
}

const stillsDir = path.join(ROOT, "tmp", "qa_stills");
fs.mkdirSync(stillsDir, { recursive: true });
fs.mkdirSync(path.dirname(outPath), { recursive: true });

const chromiumOptions = { gl: "angle" };
const errors = [];
const onBrowserLog = (l) => {
  if (l.type === "error") {
    errors.push(l.text);
    console.error(`[browser:error] ${l.text.slice(0, 300)}`);
  }
};

function purgeBundles() {
  if (!fs.existsSync(REMOTION_TMP)) return;
  for (const name of fs.readdirSync(REMOTION_TMP)) {
    if (name.startsWith("remotion-webpack-bundle-")) {
      fs.rmSync(path.join(REMOTION_TMP, name), { recursive: true, force: true });
    }
  }
}

try {
  const serveUrl = await bundle({
    entryPoint: path.resolve("src/index.ts"),
    publicDir: path.resolve("public"),
  });

  const composition = await selectComposition({
    serveUrl,
    id: "TownShort",
    browserExecutable,
    chromiumOptions,
    timeoutInMilliseconds: 60000,
    onBrowserLog,
  });

  const stillFiles = [];
  for (let i = 0; i < samples.length; i++) {
    const s = samples[i];
    const file = path.join(stillsDir, `frame_${i}.png`);
    const t0 = Date.now();
    await renderStill({
      composition,
      serveUrl,
      frame: s.frame,
      output: file,
      imageFormat: "png",
      scale,
      browserExecutable,
      chromiumOptions,
      timeoutInMilliseconds: 90000,
      onBrowserLog,
    });
    console.log(`[${i + 1}/${samples.length}] ${s.label} (${((Date.now() - t0) / 1000).toFixed(1)}s)`);
    stillFiles.push({ file, label: s.label });
  }

  const cols = 3;
  const rows = Math.ceil(stillFiles.length / cols);
  const inputs = stillFiles.flatMap((s) => ["-i", s.file]);

  const buildStack = (useLabels) => {
    const parts = [];
    if (useLabels) {
      stillFiles.forEach((s, i) => {
        const safe = s.label.replace(/[:'\\]/g, " ");
        parts.push(
          `[${i}:v]drawbox=x=0:y=0:w=iw:h=36:color=black@0.78:t=fill,drawtext=text='${safe}':fontcolor=white:fontsize=16:x=10:y=10[v${i}]`
        );
      });
    }
    const rowLabels = [];
    for (let r = 0; r < rows; r++) {
      const rowIn = [];
      for (let c = 0; c < cols; c++) {
        const idx = r * cols + c;
        if (idx < stillFiles.length) rowIn.push(useLabels ? `[v${idx}]` : `[${idx}:v]`);
      }
      parts.push(`${rowIn.join("")}hstack=inputs=${rowIn.length}[r${r}]`);
      rowLabels.push(`[r${r}]`);
    }
    parts.push(`${rowLabels.join("")}vstack=inputs=${rowLabels.length}[out]`);
    return parts.join(";");
  };

  try {
    execFileSync("ffmpeg", ["-y", ...inputs, "-filter_complex", buildStack(true), "-map", "[out]", outPath], {
      stdio: "pipe",
    });
  } catch {
    execFileSync("ffmpeg", ["-y", ...inputs, "-filter_complex", buildStack(false), "-map", "[out]", outPath], {
      stdio: "pipe",
    });
  }

  console.log(`Saved QA sheet: ${outPath}`);
  if (errors.length > 0) {
    console.error(`Browser errors (${errors.length}):\n${errors.join("\n")}`);
    process.exitCode = 1;
  }
} finally {
  purgeBundles();
  fs.rmSync(stillsDir, { recursive: true, force: true });
}
