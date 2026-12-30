#!/usr/bin/env node
// Renders an episode JSON to a broadcast 1080x1920 30fps H.264 yuv420p MP4 on Apple Metal (local M4 or GitHub Actions macos-latest)
// with automatic tmp/remotion-tmp isolation, ANGLE -> SwANGLE fallback, and webpack bundle cleanup.
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";

const ROOT = process.cwd();
const REMOTION_TMP = path.join(ROOT, "tmp", "remotion-tmp");
fs.mkdirSync(REMOTION_TMP, { recursive: true });
process.env.REMOTION_TMP = process.env.TMPDIR = process.env.TEMP = process.env.TMP = REMOTION_TMP;

const { bundle } = await import("@remotion/bundler");
const { renderMedia, selectComposition } = await import("@remotion/renderer");

const MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const browserExecutable =
  process.env.REMOTION_CHROME_EXECUTABLE || (fs.existsSync(MAC_CHROME) ? MAC_CHROME : undefined);

const episodePath = path.resolve(process.argv[2] || "src/data/episode.json");
const episode = JSON.parse(fs.readFileSync(episodePath, "utf8"));
const defaultOut = path.join("out", `${episode.id || "render"}.mp4`);
const outPath = path.resolve(process.argv[3] || defaultOut);
const preferredGl = process.env.REMOTION_GL || "angle";
const concurrency = Number(
  process.env.REMOTION_CONCURRENCY || (preferredGl === "swangle" ? "3" : "2")
);

fs.mkdirSync(path.dirname(outPath), { recursive: true });

function purgeBundles() {
  if (!fs.existsSync(REMOTION_TMP)) return;
  for (const name of fs.readdirSync(REMOTION_TMP)) {
    if (name.startsWith("remotion-webpack-bundle-")) {
      fs.rmSync(path.join(REMOTION_TMP, name), { recursive: true, force: true });
    }
  }
}

async function runRemotionRender(serveUrl, glMode) {
  const t0 = Date.now();
  let lastPct = -1;
  const inputProps = { episode, post: { gl: glMode } };
  const composition = await selectComposition({
    serveUrl,
    id: "TownShort",
    inputProps,
    browserExecutable,
    chromiumOptions: { gl: glMode },
    timeoutInMilliseconds: 90000,
  });

  await renderMedia({
    composition,
    serveUrl,
    codec: "h264",
    pixelFormat: "yuv420p",
    imageFormat: "jpeg",
    jpegQuality: 92,
    outputLocation: outPath,
    inputProps,
    concurrency,
    browserExecutable,
    chromiumOptions: { gl: glMode },
    timeoutInMilliseconds: 300000,
    onProgress: ({ progress }) => {
      const pct = Math.floor(progress * 100);
      if (pct >= lastPct + 10 || pct === 100) {
        lastPct = pct;
        console.log(`[Render ${glMode}] ${pct}% (${((Date.now() - t0) / 1000).toFixed(1)}s)`);
      }
    },
  });
}

const tStart = Date.now();

try {
  console.log(
    `[Render] Bundling src/index.ts for ${episode.id} (${episode.duration_frames}f @ ${episode.fps}fps, gl=${preferredGl}, conc=${concurrency})...`
  );
  const serveUrl = await bundle({
    entryPoint: path.resolve("src/index.ts"),
    publicDir: path.resolve("public"),
  });

  try {
    await runRemotionRender(serveUrl, preferredGl);
  } catch (err) {
    if (preferredGl !== "swangle") {
      console.warn(`[Render] ${preferredGl} failed (${err?.message || err}); falling back to swangle...`);
      await runRemotionRender(serveUrl, "swangle");
    } else {
      throw err;
    }
  }

  // Normalize JPEG-sourced yuvj420p to strict broadcast Rec.709 TV-range yuv420p + faststart for YouTube Shorts & IG Reels
  const normPath = `${outPath}.norm.mp4`;
  execFileSync(
    "ffmpeg",
    [
      "-y", "-v", "error", "-i", outPath,
      "-vf", "scale=in_range=full:out_range=tv,format=yuv420p",
      "-c:v", "libx264", "-pix_fmt", "yuv420p", "-color_range", "tv",
      "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
      "-crf", "19", "-preset", "fast",
      "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
      "-movflags", "+faststart",
      normPath,
    ],
    { stdio: "inherit" }
  );
  fs.renameSync(normPath, outPath);

  const mb = (fs.statSync(outPath).size / (1024 * 1024)).toFixed(2);
  console.log(`[Render OK] ${outPath} (${mb} MB in ${((Date.now() - tStart) / 1000).toFixed(1)}s)`);
} finally {
  purgeBundles();
}
