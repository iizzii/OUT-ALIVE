import type { Shot, TownEpisode, Vec3 } from "../schema/town_episode.schema";

export interface CameraRigState {
  pos: Vec3;
  look: Vec3;
  fov: number;
  rollRad: number;
  focusTarget: Vec3;
}

export interface LiveActorAnchor {
  id: string;
  pos: Vec3;
  headPos: Vec3;
  rightWristPos: Vec3;
  scale: number;
  facingRad: number;
}

export interface LivePropAnchor {
  assetId: string;
  pos: Vec3;
  focusPos: Vec3;
}

export function shotIndexAt(episode: TownEpisode, frame: number): number {
  for (let i = 0; i < episode.shots.length; i++) {
    const s = episode.shots[i];
    if (frame >= s.start_frame && frame <= s.end_frame) return i;
  }
  return Math.max(0, episode.shots.length - 1);
}

export function resolveAnchor(
  ref: string | Vec3 | undefined,
  setAnchors: Record<string, Vec3>,
  fallback: Vec3 = [0, 0, 0]
): Vec3 {
  if (!ref) return fallback;
  if (Array.isArray(ref)) return [ref[0], ref[1], ref[2]];
  const found = setAnchors[ref];
  return found ? [found[0], found[1], found[2]] : fallback;
}

const clamp01 = (v: number) => Math.max(0, Math.min(1, v));
const smoother = (u: number) => {
  const x = clamp01(u);
  return x * x * x * (x * (6 * x - 15) + 10);
};
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

/**
 * Cinema 9:16 Portrait Director:
 * - Telephoto 34°-40° FOV for flattering closeups & portraits (zero distorted wide-angle blobs!)
 * - Generous headroom (NEVER scalps hair or Santa hat!)
 * - Tall-entity low-angle awareness (Santa ALWAYS looks huge & menacing, NEVER 4ft tall!)
 * - Hero composition lifted slightly above bottom-third viral captions
 * - Dutch tilt clamped to tasteful cinematic horror range (±4.5° max)
 */
export function computeShotCamera(
  shot: Shot,
  shotProg: number,
  tSec: number,
  actors: LiveActorAnchor[],
  setAnchors: Record<string, Vec3>,
  liveProps: LivePropAnchor[] = [],
  isIndoor = false
): CameraRigState {
  const ease = smoother(shotProg);

  const primary =
    (shot.focus_actor ? actors.find((a) => a.id === shot.focus_actor) : undefined) ?? actors[0];
  const secondary = actors.find((a) => a.id !== primary?.id);
  const heroProp = liveProps[0];

  const scale = primary?.scale ?? 1.0;
  const head: Vec3 = primary ? primary.headPos : heroProp ? heroProp.focusPos : [0, 1.7, 0];
  const px = primary ? primary.pos[0] : heroProp ? heroProp.pos[0] : 0;
  const pz = primary ? primary.pos[2] : heroProp ? heroProp.pos[2] : 0;
  const chestY = primary ? primary.pos[1] + 1.12 * scale : heroProp ? heroProp.focusPos[1] : 1.15;

  let pos: Vec3 = [px, chestY + 0.25, pz + 4.4];
  let look: Vec3 = [px, chestY + 0.05, pz];
  let fov = 40;
  let baseRollDeg = Math.max(-4.5, Math.min(4.5, shot.dutch_deg ?? 0));

  switch (shot.camera) {
    case "establishing_wide": {
      // Prominent protagonist walking down glowing narrow Christmas lane with colorful houses on BOTH sides!
      pos = [
        lerp(px - 0.65, px + 0.22, ease),
        lerp(1.58, 1.46, ease),
        lerp(pz + 4.35, pz + 3.65, ease),
      ];
      look = [px, chestY + 0.22, pz - 1.5];
      fov = 44;
      break;
    }
    case "medium_narrator": {
      // Flattering 38° waist-up portrait with generous headroom (NEVER scalps head!) & rich room/window behind
      const dStart = 4.25;
      const dEnd = dStart * (1 - Math.min(0.16, shot.dolly_strength ?? 0.12));
      pos = [
        lerp(px + 0.36, px - 0.14, ease),
        lerp(head[1] - 0.06, head[1] - 0.10, ease),
        lerp(pz + dStart, pz + dEnd, ease),
      ];
      look = [px - 0.04, head[1] - 0.18, pz];
      fov = 38;
      break;
    }
    case "closeup_dread": {
      // Cinematic 34° telephoto emotional close-up with full hair/headroom + breathing space above captions!
      const hasBesideProp = Boolean(heroProp);
      const midX = hasBesideProp ? lerp(head[0], heroProp!.focusPos[0], 0.36) : head[0];
      const distS = hasBesideProp ? 3.15 : 2.85;
      const distE = hasBesideProp ? 2.60 : 2.28;
      pos = [
        lerp(midX + 0.12, midX - 0.04, ease),
        lerp(head[1] + 0.02, head[1] - 0.02, ease),
        lerp(head[2] + distS, head[2] + distE, ease),
      ];
      look = [midX, head[1] - 0.10, head[2]];
      fov = 34;
      break;
    }
    case "low_angle_loom": {
      // True low-angle hero horror shot: lens at knee height looking UP at giant looming Santa!
      pos = [
        lerp(px - 0.32, px + 0.18, ease),
        lerp(0.84, 0.78, ease),
        lerp(pz + 3.65, pz + 3.05, ease),
      ];
      look = [head[0], head[1] - 0.20, head[2]];
      fov = 40;
      baseRollDeg = Math.max(-3.5, Math.min(3.5, shot.dutch_deg || 2.4));
      break;
    }
    case "over_shoulder_doors": {
      // Clean over-shoulder corridor shot: Sam's full head & reaching arm sit clearly in mid-left (NEVER cut off at bottom!)
      const target = shot.focus_anchor
        ? resolveAnchor(shot.focus_anchor, setAnchors, [0, 1.55, -10.8])
        : secondary
          ? secondary.headPos
          : [0, 1.55, -10.8];
      pos = [
        lerp(px + 0.72, px + 0.56, ease),
        lerp(head[1] + 0.04, head[1] - 0.02, ease),
        lerp(pz + 3.05, pz + 2.35, ease),
      ];
      look = [lerp(px, target[0], 0.72), Math.max(1.22, lerp(head[1] - 0.20, 1.48, 0.65)), target[2]];
      fov = 45;
      break;
    }
    case "peek_pov": {
      // TRUE OVER-THE-COUCH HIDING SHOT: sits in front of the plush KayKit couch pillows so the backrest genuinely occludes Sam's body while his wide eyes & Polaroid camera peek over the top!
      pos = [
        lerp(px - 1.55, px - 1.20, ease),
        lerp(head[1] + 0.06, head[1] + 0.02, ease),
        lerp(pz - 1.75, pz - 1.45, ease),
      ];
      look = [px - 0.04, head[1] - 0.14, pz + 0.05];
      fov = 38;
      baseRollDeg = Math.max(-3.0, Math.min(3.0, shot.dutch_deg || -1.8));
      break;
    }
    case "two_shot_confrontation": {
      // Tight, razor-clean 2-shot: towering Santa on left, small terrified Sam on right, zero clipping!
      const a = primary?.pos ?? [-0.88, 0, -0.35];
      const b = secondary?.pos ?? [0.82, 0, 0.15];
      const midX = (a[0] + b[0]) * 0.5;
      const midZ = (a[2] + b[2]) * 0.5;
      const spanX = Math.abs(a[0] - b[0]);
      const requiredHalfW = spanX * 0.5 + 0.98;
      const dist = Math.max(5.1, requiredHalfW / (0.215 * 0.86));
      pos = [
        lerp(midX - 0.22, midX + 0.18, ease),
        lerp(1.26, 1.20, ease),
        lerp(midZ + dist, midZ + dist * 0.92, ease),
      ];
      look = [midX, 1.42, midZ];
      fov = 42;
      break;
    }
    case "twist_snap_zoom": {
      const punch = 1 - Math.pow(1 - clamp01(shotProg * 2.0), 3);
      pos = [
        lerp(head[0] - 0.16, head[0] + 0.04, punch),
        lerp(head[1] - 0.04, head[1] - 0.02, punch),
        lerp(head[2] + 3.8, head[2] + 2.35, punch),
      ];
      look = [head[0], head[1] - 0.10, head[2]];
      fov = lerp(44, 34, punch);
      baseRollDeg = Math.max(-4, Math.min(4, (shot.dutch_deg || 2.8) * punch));
      break;
    }
    case "tracking_walk": {
      // Tall-entity aware! If tracking Santa (scale > 1.1), shoot from low eye-line looking UP so he towers!
      const isTallEntity = scale > 1.1;
      const camY = isTallEntity ? lerp(1.06, 0.96, ease) : lerp(head[1] + 0.10, head[1] + 0.04, ease);
      const lookY = isTallEntity ? head[1] - 0.26 : chestY + 0.02;
      pos = [
        lerp(px + 1.05, px + 0.62, ease),
        camY,
        lerp(pz + 4.15, pz + 3.45, ease),
      ];
      look = [px, lookY, pz];
      fov = 40;
      break;
    }
    case "detail_prop": {
      // Hero macro reveal directly on the REAL 3D-rendered Polaroid / Gold Locket — lifted cleanly ABOVE bottom captions!
      if (heroProp) {
        const fp = heroProp.focusPos;
        pos = [
          lerp(fp[0] + 0.12, fp[0] - 0.02, ease),
          lerp(fp[1] + 0.05, fp[1] + 0.01, ease),
          lerp(fp[2] + 2.02, fp[2] + 1.62, ease),
        ];
        // Aim below Polaroid center so the entire card + "DEC 25 00:01" border sits cleanly ABOVE bottom-13% captions!
        look = [fp[0], fp[1] - 0.20, fp[2]];
        fov = 34;
      } else {
        // Tight macro push-in onto a scene anchor (e.g. rattling brass padlock on locked third door in s11b!)
        const anchor = shot.focus_anchor
          ? resolveAnchor(shot.focus_anchor, setAnchors, primary?.rightWristPos ?? [0, 1.2, 0])
          : primary?.rightWristPos ?? [0, 1.2, 0];
        pos = [
          lerp(anchor[0] + 0.22, anchor[0] - 0.04, ease),
          lerp(anchor[1] + 0.12, anchor[1] + 0.02, ease),
          lerp(anchor[2] + 1.85, anchor[2] + 1.25, ease),
        ];
        look = [anchor[0], anchor[1] - 0.06, anchor[2]];
        fov = 34;
      }
      break;
    }
    case "slow_orbit_reveal": {
      // Clean unobstructed emotional orbit keeping protagonist centered in upper-middle frame!
      const center: Vec3 = heroProp && !primary ? heroProp.focusPos : [px, head[1] - 0.28, pz];
      const rad = lerp(4.15, 3.55, ease);
      const ang = lerp(-0.24, 0.16, ease);
      pos = [
        center[0] + Math.sin(ang) * rad,
        lerp(center[1] + 0.28, center[1] + 0.16, ease),
        center[2] + Math.cos(ang) * rad,
      ];
      look = [center[0], center[1] - 0.05, center[2]];
      fov = 38;
      break;
    }
    case "vertigo_dolly": {
      const target: Vec3 = [head[0], head[1] - 0.12, head[2]];
      const dist = lerp(2.8, 4.4, ease);
      fov = lerp(48, 32, ease);
      pos = [target[0] + 0.14, target[1] + 0.06, target[2] + dist];
      look = target;
      baseRollDeg = lerp(0, Math.max(-3.5, Math.min(3.5, shot.dutch_deg || 2.2)), ease);
      break;
    }
  }

  // Organic cinematic handheld micro-drift + subtle horror tremble when shake_strength > 0
  const breatheX = Math.sin(tSec * 1.1) * 0.025 + Math.sin(tSec * 0.5) * 0.012;
  const breatheY = Math.cos(tSec * 0.9) * 0.020;
  const shake = shot.shake_strength ?? 0;
  const decay = shot.camera === "twist_snap_zoom" ? Math.max(0, 1 - shotProg * 1.8) : 1;
  const sx = shake > 0 ? Math.sin(tSec * 34) * shake * decay * 0.055 : 0;
  const sy = shake > 0 ? Math.cos(tSec * 27) * shake * decay * 0.045 : 0;

  let fx = pos[0] + breatheX + sx;
  let fy = Math.max(0.62, pos[1] + breatheY + sy);
  let fz = pos[2];

  if (isIndoor) {
    fx = Math.max(-4.3, Math.min(4.3, fx));
    fy = Math.min(4.3, fy);
    fz = Math.max(-9.6, Math.min(9.6, fz));
  }

  return {
    pos: [fx, fy, fz],
    look,
    fov,
    rollRad: (baseRollDeg * Math.PI) / 180,
    focusTarget: [px, chestY, pz],
  };
}
