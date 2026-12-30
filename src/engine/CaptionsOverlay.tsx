import React from "react";
import { AbsoluteFill, staticFile, useCurrentFrame } from "remotion";
import { shotIndexAt } from "./director";
import type { TownEpisode, WordTiming } from "../schema/town_episode.schema";

const CAPTION_FONT_CSS = `@font-face {
  font-family: 'TownCaption';
  src: url('${staticFile("fonts/Roboto-Black.ttf")}') format('truetype');
  font-weight: 900;
  font-style: normal;
  font-display: block;
}`;

function buildKineticChunks(words: WordTiming[]): WordTiming[][] {
  const chunks: WordTiming[][] = [];
  let i = 0;
  while (i < words.length) {
    const first = words[i];
    const cleanLen = first.word.replace(/[^a-zA-Z0-9]/g, "").length;
    if (cleanLen >= 10 || /[.!?…]$/.test(first.word) || i === words.length - 1) {
      chunks.push([first]);
      i += 1;
      continue;
    }
    const second = words[i + 1];
    const twoLen = first.word.length + second.word.length;
    const canTakeThird =
      i + 2 < words.length &&
      !/[,.!?…]$/.test(second.word) &&
      twoLen <= 10 &&
      words[i + 2].word.length <= 5;
    if (canTakeThird) {
      chunks.push([first, second, words[i + 2]]);
      i += 3;
    } else if (twoLen <= 15) {
      chunks.push([first, second]);
      i += 2;
    } else {
      chunks.push([first]);
      i += 1;
    }
  }
  return chunks;
}

/**
 * Viral High-Retention Shorts Captions (matching Image 1: large, centered lower-third,
 * bold high-contrast White / vivid Yellow / Horror Crimson with thick crisp Black stroke).
 */
export const CaptionsOverlay: React.FC<{ episode: TownEpisode }> = ({ episode }) => {
  const f = useCurrentFrame();
  const idx = shotIndexAt(episode, f);
  const shot = episode.shots[idx];

  if (!shot || f < shot.start_frame || f > shot.end_frame) return null;

  const words: WordTiming[] =
    shot.words.length > 0
      ? shot.words
      : (() => {
          const toks = shot.text.trim().split(/\s+/).filter(Boolean);
          const span = Math.max(1, shot.end_frame - shot.start_frame);
          const step = span / Math.max(1, toks.length);
          return toks.map((word, wi) => ({
            word,
            start_frame: Math.round(shot.start_frame + wi * step),
            end_frame: Math.round(shot.start_frame + (wi + 1) * step) - 1,
          }));
        })();

  const chunks = buildKineticChunks(words);
  let activeChunk = chunks.find(
    (ch) => f >= ch[0].start_frame && f <= ch[ch.length - 1].end_frame
  );
  if (!activeChunk) {
    for (const ch of chunks) {
      if (f >= ch[0].start_frame) activeChunk = ch;
    }
    if (!activeChunk) activeChunk = chunks[0];
  }
  if (!activeChunk) return null;

  const lastWordEnd = words[words.length - 1]?.end_frame ?? shot.end_frame;
  if (idx === episode.shots.length - 1 && f > lastWordEnd + 10) return null;

  const chunkAge = Math.max(0, f - activeChunk[0].start_frame);
  const norm = (w: string) => w.toLowerCase().replace(/[^a-z0-9]/g, "");
  const emphasisSet = new Set((shot.emphasis_words ?? []).map(norm).filter(Boolean));
  const isEmphasis = activeChunk.some((w) => emphasisSet.has(norm(w.word)));
  const isEntityVoice = shot.voice === "entity";

  const popScale = isEmphasis
    ? chunkAge < 4
      ? 1.14 - (chunkAge / 4) * 0.08
      : 1.06
    : chunkAge < 3
      ? 0.94 + (chunkAge / 3) * 0.06
      : 1.0;

  const tiltDeg = isEmphasis ? (idx % 2 === 0 ? -1.8 : 1.8) : 0;

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <style>{CAPTION_FONT_CSS}</style>

      <div
        style={{
          position: "absolute",
          bottom: "16.5%",
          left: "5%",
          right: "5%",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transform: `scale(${popScale}) rotate(${tiltDeg}deg)`,
          transformOrigin: "center center",
        }}
      >
        <div
          style={{
            fontFamily: "'TownCaption', 'Arial Black', Impact, sans-serif",
            fontWeight: 900,
            fontSize: isEmphasis ? 86 : 76,
            lineHeight: 1.08,
            letterSpacing: "0.02em",
            wordSpacing: "0.12em",
            textAlign: "center",
            textTransform: "uppercase",
            color: isEntityVoice ? "#ffe45e" : "#ffffff",
            WebkitTextStroke: "15px #05060a",
            paintOrder: "stroke fill",
            textShadow: "0 7px 0 #05060a, 0 12px 26px rgba(0, 0, 0, 0.96)",
          }}
        >
          {activeChunk.map((w, wi) => {
            const wordEmph = emphasisSet.has(norm(w.word));
            const color = wordEmph
              ? "#ffe84d"
              : undefined;
            return (
              <span key={`${w.word}-${wi}`} style={{ color }}>
                {wi > 0 ? " " : ""}
                {w.word.trim()}
              </span>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};
