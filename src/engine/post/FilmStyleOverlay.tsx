import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import type { FilmStyleId } from "../../schema/town_episode.schema";

const pad2 = (n: number) => String(Math.floor(n)).padStart(2, "0");

export const FilmStyleOverlay: React.FC<{
  styleId?: FilmStyleId;
  townName: string;
  beatPulse?: number;
}> = ({ styleId = "cinema_3d", townName, beatPulse = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (styleId === "cinema_3d") return null;

  const totalSec = frame / Math.max(1, fps);
  const hh = pad2(totalSec / 3600);
  const mm = pad2((totalSec % 3600) / 60);
  const ss = pad2(totalSec % 60);
  const ff = pad2(frame % Math.max(1, fps));
  const blinkOn = Math.floor(totalSec * 2) % 2 === 0;

  if (styleId === "vhs_found_footage") {
    const glitchY = ((frame * 17) % 100);
    const barOpacity = beatPulse > 0.45 ? 0.16 + beatPulse * 0.14 : 0.05;
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        {/* Crisp CRT scanlines */}
        <AbsoluteFill
          style={{
            background:
              "repeating-linear-gradient(0deg, rgba(0,0,0,0.20) 0px, rgba(0,0,0,0.20) 2px, transparent 2px, transparent 5px)",
            opacity: 0.72,
          }}
        />
        {/* Subtle warm analog edge burn */}
        <AbsoluteFill
          style={{
            background:
              "radial-gradient(ellipse at center, transparent 62%, rgba(255,140,70,0.12) 90%, rgba(10,6,18,0.52) 100%)",
          }}
        />
        {/* Beat-synced VHS tracking glitch bar */}
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: `${glitchY}%`,
            height: 22,
            background: "linear-gradient(180deg, transparent, rgba(255,255,255,0.45), rgba(80,220,255,0.22), transparent)",
            opacity: barOpacity,
            transform: beatPulse > 0.5 ? `translateX(${((frame % 5) - 2) * 5}px)` : "none",
          }}
        />
        {/* Top-left REC + VHS timestamp */}
        <div
          style={{
            position: "absolute",
            top: 64,
            left: 56,
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            fontSize: 34,
            fontWeight: 700,
            letterSpacing: 3,
            color: "#f6f3e8",
            textShadow: "2px 0 0 rgba(255,50,70,0.65), -2px 0 0 rgba(70,220,255,0.55)",
          }}
        >
          <span style={{ color: "#ff2d3d", opacity: blinkOn ? 1 : 0.25 }}>●</span> REC
        </div>
        <div
          style={{
            position: "absolute",
            top: 64,
            right: 56,
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            fontSize: 30,
            fontWeight: 600,
            letterSpacing: 2,
            color: "rgba(248,244,230,0.90)",
            textShadow: "1px 0 0 rgba(255,60,60,0.5), -1px 0 0 rgba(70,200,255,0.5)",
          }}
        >
          SP {mm}:{ss}:{ff}
        </div>
      </AbsoluteFill>
    );
  }

  if (styleId === "security_cam_cctv") {
    const bracketStyle: React.CSSProperties = {
      position: "absolute",
      width: 68,
      height: 68,
      borderColor: "rgba(182,255,214,0.72)",
      borderStyle: "solid",
      borderWidth: 0,
    };
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        {/* Cool night-vision tint wash + faint horizontal raster */}
        <AbsoluteFill
          style={{
            background: "rgba(20, 68, 56, 0.16)",
            mixBlendMode: "screen",
          }}
        />
        <AbsoluteFill
          style={{
            background:
              "repeating-linear-gradient(0deg, rgba(0,25,18,0.16) 0px, rgba(0,25,18,0.16) 1px, transparent 1px, transparent 4px)",
          }}
        />
        {/* Corner reticle brackets */}
        <div style={{ ...bracketStyle, top: 44, left: 40, borderTopWidth: 4, borderLeftWidth: 4 }} />
        <div style={{ ...bracketStyle, top: 44, right: 40, borderTopWidth: 4, borderRightWidth: 4 }} />
        <div style={{ ...bracketStyle, bottom: 44, left: 40, borderBottomWidth: 4, borderLeftWidth: 4 }} />
        <div style={{ ...bracketStyle, bottom: 44, right: 40, borderBottomWidth: 4, borderRightWidth: 4 }} />
        {/* HUD Header */}
        <div
          style={{
            position: "absolute",
            top: 66,
            left: 66,
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            fontSize: 28,
            fontWeight: 700,
            letterSpacing: 2.5,
            color: "#cbffe0",
            textShadow: "0 2px 6px rgba(0,0,0,0.8)",
          }}
        >
          <span style={{ color: "#ff3b4a", opacity: blinkOn ? 1 : 0.2 }}>●</span> CAM-04 // LIVE
        </div>
        <div
          style={{
            position: "absolute",
            top: 104,
            left: 66,
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            fontSize: 22,
            letterSpacing: 2,
            color: "rgba(203,255,224,0.82)",
            textShadow: "0 2px 6px rgba(0,0,0,0.8)",
          }}
        >
          {townName.toUpperCase()} — {hh}:{mm}:{ss}:{ff}
        </div>
      </AbsoluteFill>
    );
  }

  if (styleId === "analog_horror_35mm") {
    const flicker = 0.03 + ((Math.sin(frame * 1.9) * 0.5 + 0.5) * 0.035) + beatPulse * 0.03;
    return (
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        {/* Warm 35mm halation & dark sprocket border framing */}
        <AbsoluteFill
          style={{
            background:
              "radial-gradient(ellipse at center, transparent 58%, rgba(255,155,80,0.10) 80%, rgba(12,8,6,0.68) 100%)",
            boxShadow: "inset 0 0 0 18px rgba(8,6,6,0.92)",
          }}
        />
        {/* Organic projector micro-flicker */}
        <AbsoluteFill
          style={{
            background: `rgba(255, 226, 190, ${flicker.toFixed(3)})`,
            mixBlendMode: "overlay",
          }}
        />
      </AbsoluteFill>
    );
  }

  // noir_thriller: crisp silver-slate desaturated thriller wash keeping vivid reds alive
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <AbsoluteFill
        style={{
          background:
            "linear-gradient(180deg, rgba(16,22,34,0.22) 0%, rgba(28,34,46,0.08) 50%, rgba(8,10,16,0.34) 100%)",
          backdropFilter: "saturate(0.32) contrast(1.16)",
        }}
      />
    </AbsoluteFill>
  );
};
