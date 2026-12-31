import type { Shot, TownEpisode, Vec3 } from "../schema/town_episode.schema";

export interface CameraRigState {
  pos: Vec3;
  look: Vec3;
  fov: number;
  rollRad: number;
  focusTarget: Vec3;
  /** Optional explicit DoF focus distance override (enables real cinematic rack-focus pulls!). */
  focusDistOverride?: number;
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
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const smoothstep = (u: number) => {
  const x = clamp01(u);
  return x * x * (3 - 2 * x);
};

/**
 * Cut-on-motion cinema glide curve: enters already moving (~38% cruise speed) and exits still gliding
 * so edits flow seamlessly from beat to beat without robotic start/stop PowerPoint braking!
 */
const glide = (u: number) => {
  const x = clamp01(u);
  return 0.38 * x + 0.62 * smoothstep(x);
};

/** Smooth exponential ease-out with subtle micro-settle for snap zooms & shock reveals. */
const snapSettle = (u: number) => {
  const x = clamp01(u);
  const fast = 1 - Math.pow(1 - Math.min(1, x * 2.4), 3);
  const settle = Math.sin(Math.min(1, x * 2.4) * Math.PI) * 0.045 * Math.exp(-x * 4.5);
  return clamp01(fast + settle);
};

/**
 * Deterministic 4-octave 1D Fractal Brownian Motion (incommensurate irrational frequencies)
 * for authentic Steadicam / handheld organic drift & trauma impulses — ZERO mechanical sine vibration!
 */
function fbm1D(t: number, seed: number): number {
  return (
    0.50 * Math.sin(t * 1.13 + seed * 1.71) +
    0.26 * Math.sin(t * 2.47 + seed * 3.19) +
    0.15 * Math.sin(t * 5.21 + seed * 5.83) +
    0.09 * Math.sin(t * 10.93 + seed * 8.41)
  );
}

/** High-frequency multi-octave handheld trauma noise for shock beats & dread trembling. */
function traumaNoise(t: number, seed: number): number {
  return (
    0.48 * Math.sin(t * 17.3 + seed * 2.1) +
    0.32 * Math.sin(t * 29.7 + seed * 4.7) +
    0.20 * Math.sin(t * 47.1 + seed * 7.3)
  );
}

/** Compute polar orbit position around a target center for true curved 3D parallax! */
function orbitPos(center: Vec3, radius: number, angleRad: number, yOffset: number): Vec3 {
  return [
    center[0] + Math.sin(angleRad) * radius,
    center[1] + yOffset,
    center[2] + Math.cos(angleRad) * radius,
  ];
}

/**
 * V4 Cinema 9:16 Portrait Director:
 * - Curved 3D polar/jib/crane paths for genuine foreground-to-background parallax on every shot
 * - Cut-on-motion velocity curves (zero robotic stop-and-start braking between edits)
 * - Independent 4-octave fBm handheld position, operator aim-lag & subtle organic horizon float
 * - Dynamic lens focal-length storytelling (slow dread compression, true Hitchcock dolly-zoom)
 * - Cinematic rack-focus pulls & horror tilt-up reveals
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
  const g = glide(shotProg);
  const s = smoothstep(shotProg);
  const shotSeed =
    (shot.id.charCodeAt(0) * 13 + (shot.id.charCodeAt(shot.id.length - 1) || 7) * 7) * 0.37;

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
  let focusDistOverride: number | undefined;
  let handheldWeight = 1.0;
  let walkBobAmp = 0.0;

  switch (shot.camera) {
    case "establishing_wide": {
      // Sweeping Steadicam jib arc — auto-pulls back when framing huge arenas, crowds, or towering giants!
      const maxSc = actors.reduce((m, a) => Math.max(m, a.scale), 1.0);
      const hasCrowd = (shot.crowd?.count ?? 0) > 0;
      const scaleMul = maxSc > 2.2 ? Math.min(3.4, maxSc * 0.42) : hasCrowd ? 1.55 : 1.0;
      const ang = lerp(-0.22, 0.14, g);
      const rad = lerp(4.65 * scaleMul, 3.65 * scaleMul, g);
      const pivot: Vec3 = [px, chestY, pz];
      pos = orbitPos(pivot, rad, ang, lerp(0.58 * scaleMul, 0.30 * scaleMul, g));
      look = [lerp(px + 0.12, px - 0.04, g), lerp(chestY + 0.24 * scaleMul, chestY + 0.14 * scaleMul, g), pz - 1.4];
      fov = lerp(47.5, 43.0, g);
      walkBobAmp = 0.022;
      break;
    }
    case "medium_narrator": {
      // Curved Steadicam parallax arc (angle -13° -> +9°) + subtle telephoto push-in so room depth glides behind!
      const dStart = 4.35;
      const dEnd = dStart * (1 - Math.min(0.18, Math.max(0.10, shot.dolly_strength ?? 0.14)));
      const rad = lerp(dStart, dEnd, g);
      const ang = lerp(0.18, -0.14, g);
      const pivot: Vec3 = [px, head[1] - 0.16, pz];
      pos = orbitPos(pivot, rad, ang, lerp(0.12, 0.04, g));
      // Subtle Rule-of-Thirds micro-lead framing
      look = [px + lerp(-0.08, 0.04, g), head[1] - 0.18, pz];
      fov = lerp(40.0, 36.5, g);
      break;
    }
    case "closeup_dread": {
      // Hitchcock slow dread push-in: curved arc + tightening telephoto lens (36.5° -> 31.5°) + creeping horizon tilt!
      const hasBesideProp = Boolean(heroProp);
      const midX = hasBesideProp ? lerp(head[0], heroProp!.focusPos[0], 0.36) : head[0];
      const pivot: Vec3 = [midX, head[1] - 0.08, head[2]];
      const rad = lerp(hasBesideProp ? 3.22 : 2.95, hasBesideProp ? 2.55 : 2.18, g);
      const ang = lerp(0.12, -0.08, g);
      pos = orbitPos(pivot, rad, ang, lerp(0.08, -0.02, g));
      look = [midX + lerp(0.03, -0.02, g), head[1] - 0.10, head[2]];
      fov = lerp(36.5, 31.5, g);
      baseRollDeg = lerp(baseRollDeg * 0.4, baseRollDeg + (baseRollDeg === 0 ? 1.4 : 0), g);
      handheldWeight = 1.15;
      break;
    }
    case "low_angle_loom": {
      // True Horror Tilt-Up Reveal: curved low sweep tilting smoothly UP from Santa's looming torso into his shadowed eyes!
      const pivot: Vec3 = [px, chestY, pz];
      const rad = lerp(3.85, 2.95, g);
      const ang = lerp(-0.18, 0.12, g);
      pos = orbitPos(pivot, rad, ang, lerp(-0.78, -0.58, g));
      pos[1] = Math.max(0.70, pos[1]);
      // Tilt smoothly upward across the beat so Santa feels truly colossal!
      const tiltTargetY = lerp(head[1] - 0.48, head[1] - 0.12, s);
      look = [head[0], tiltTargetY, head[2]];
      fov = lerp(43.0, 37.0, g);
      baseRollDeg = lerp(0.6, Math.max(-3.6, Math.min(3.6, shot.dutch_deg || 2.8)), g);
      handheldWeight = 1.2;
      break;
    }
    case "over_shoulder_doors": {
      // Steadicam walk-in past Sam's shoulder with walking stride cadence + smooth RACK-FOCUS pull to the locked door!
      const target = shot.focus_anchor
        ? resolveAnchor(shot.focus_anchor, setAnchors, [0, 1.55, -10.8])
        : secondary
          ? secondary.headPos
          : [0, 1.55, -10.8];
      pos = [
        lerp(px + 0.84, px + 0.50, g),
        lerp(head[1] + 0.08, head[1] - 0.03, g),
        lerp(pz + 3.25, pz + 2.15, g),
      ];
      // Pan smoothly from glancing past Sam's silhouette deeper into the glowing red hallway door
      const panWeight = lerp(0.62, 0.84, s);
      look = [
        lerp(px, target[0], panWeight),
        Math.max(1.20, lerp(head[1] - 0.22, 1.48, panWeight)),
        target[2],
      ];
      fov = lerp(46.5, 42.0, g);
      walkBobAmp = 0.028;
      // Smooth cinema rack-focus pull: starts on Sam's near shoulder, racks smoothly down hallway onto the third door!
      const distToSam = Math.hypot(pos[0] - px, pos[1] - head[1], pos[2] - pz);
      const distToDoor = Math.hypot(pos[0] - target[0], pos[1] - target[1], pos[2] - target[2]);
      focusDistOverride = lerp(distToSam, distToDoor, smoothstep((shotProg - 0.15) / 0.65));
      break;
    }
    case "peek_pov": {
      // Handheld Stealth Spying Arc over plush KayKit sofa cushions: nervous micro-breath + creeping sideways parallax!
      const pivot: Vec3 = [px, head[1] - 0.10, pz];
      const ang = lerp(-2.35, -2.52, g); // glides smoothly across the front of the sofa backrest!
      const rad = lerp(2.38, 1.88, g);
      pos = orbitPos(pivot, rad, ang, lerp(0.14, 0.04, g));
      look = [px - 0.04, head[1] - 0.14, pz + 0.04];
      fov = lerp(39.5, 34.5, g);
      baseRollDeg = lerp(-0.8, Math.max(-3.0, Math.min(3.0, shot.dutch_deg || -2.2)), g);
      handheldWeight = 1.35;
      break;
    }
    case "two_shot_confrontation": {
      // Slow Predatory Arcing Orbit curving from Sam's perspective toward towering Santa + slow tightening lens!
      const a = primary?.pos ?? [-0.88, 0, -0.35];
      const b = secondary?.pos ?? [0.82, 0, 0.15];
      const midX = (a[0] + b[0]) * 0.5;
      const midZ = (a[2] + b[2]) * 0.5;
      const spanX = Math.abs(a[0] - b[0]);
      const requiredHalfW = spanX * 0.5 + 0.98;
      const baseDist = Math.max(5.05, requiredHalfW / (0.215 * 0.86));
      const pivot: Vec3 = [midX, 1.34, midZ];
      const ang = lerp(0.16, -0.15, g);
      const rad = lerp(baseDist * 1.04, baseDist * 0.90, g);
      pos = orbitPos(pivot, rad, ang, lerp(-0.04, -0.16, g));
      look = [lerp(midX + 0.08, midX - 0.10, g), 1.40, midZ];
      fov = lerp(43.5, 38.5, g);
      baseRollDeg = lerp(-0.8, 1.6, g);
      handheldWeight = 1.15;
      break;
    }
    case "twist_snap_zoom": {
      // Snappy horror whip-punch with damped spring overshoot + decaying trauma shock recoil!
      const p = snapSettle(shotProg);
      const pivot: Vec3 = [head[0], head[1] - 0.08, head[2]];
      const rad = lerp(3.95, 2.15, p);
      const ang = lerp(-0.14, 0.05, p);
      pos = orbitPos(pivot, rad, ang, lerp(-0.08, -0.02, p));
      look = [head[0], head[1] - 0.10, head[2]];
      fov = lerp(47.0, 31.5, p);
      baseRollDeg = Math.max(-4.2, Math.min(4.2, (shot.dutch_deg || 3.2) * p));
      handheldWeight = 1.45;
      break;
    }
    case "tracking_walk": {
      // Fluid Steadicam Lead-Arc Track with organic footstep cadence & tall-entity low upward angle!
      const isTallEntity = scale > 1.1;
      const pivot: Vec3 = [px, isTallEntity ? head[1] - 0.30 : chestY, pz];
      const ang = lerp(0.32, 0.08, g);
      const rad = lerp(4.25, 3.35, g);
      pos = orbitPos(pivot, rad, ang, isTallEntity ? lerp(-0.92, -1.05, g) : lerp(0.32, 0.16, g));
      pos[1] = Math.max(0.76, pos[1]);
      look = [px + lerp(0.06, -0.04, g), isTallEntity ? head[1] - 0.24 : chestY + 0.04, pz];
      fov = lerp(42.0, 37.5, g);
      walkBobAmp = isTallEntity ? 0.018 : 0.026;
      break;
    }
    case "detail_prop": {
      // Curved Macro Hero Push-In: gentle arc rotates specular HDRI reflections across gold locket / brass padlock!
      if (heroProp) {
        const fp = heroProp.focusPos;
        const pivot: Vec3 = [fp[0], fp[1] - 0.18, fp[2]];
        const rad = lerp(2.08, 1.56, g);
        const ang = lerp(0.14, -0.10, g);
        pos = orbitPos(pivot, rad, ang, lerp(0.24, 0.16, g));
        look = [fp[0], fp[1] - 0.20, fp[2]];
        fov = lerp(36.0, 31.5, g);
        handheldWeight = 0.85;
      } else {
        const anchor = shot.focus_anchor
          ? resolveAnchor(shot.focus_anchor, setAnchors, primary?.rightWristPos ?? [0, 1.2, 0])
          : primary?.rightWristPos ?? [0, 1.2, 0];
        const pivot: Vec3 = [anchor[0], anchor[1] - 0.04, anchor[2]];
        const rad = lerp(1.92, 1.20, g);
        const ang = lerp(0.18, -0.12, g);
        pos = orbitPos(pivot, rad, ang, lerp(0.16, 0.04, g));
        look = [anchor[0], anchor[1] - 0.06, anchor[2]];
        fov = lerp(36.0, 31.0, g);
        handheldWeight = 1.05;
      }
      break;
    }
    case "slow_orbit_reveal": {
      // Sweeping 42° Cinema Crane Orbit descending gracefully around the subject for maximum emotional depth!
      const center: Vec3 = heroProp && !primary ? heroProp.focusPos : [px, head[1] - 0.26, pz];
      const rad = lerp(4.25, 3.45, g);
      const ang = lerp(-0.38, 0.32, g);
      pos = orbitPos(center, rad, ang, lerp(0.36, 0.10, g));
      look = [center[0], center[1] - 0.04, center[2]];
      fov = lerp(40.0, 36.0, g);
      break;
    }
    case "vertigo_dolly": {
      // True Mathematically-Locked Hitchcock Dolly-Zoom: subject stays constant screen size while background warps!
      const target: Vec3 = [head[0], head[1] - 0.12, head[2]];
      const dist = lerp(2.55, 4.55, g);
      // Lock projected vertical half-height = dist * tan(fov/2) = constant (1.14m)!
      const lockedHalfH = 1.14;
      fov = (2 * Math.atan(lockedHalfH / dist) * 180) / Math.PI;
      const ang = lerp(-0.08, 0.10, g);
      pos = orbitPos(target, dist, ang, lerp(0.10, 0.02, g));
      look = target;
      baseRollDeg = lerp(0, Math.max(-3.5, Math.min(3.5, shot.dutch_deg || 2.5)), g);
      handheldWeight = 1.25;
      break;
    }
    case "aerial_vista": {
      // High cinema drone/crane sweep descending over wide plazas, coastal harbors, bridges & crowds!
      const giant = actors.find((a) => a.scale > 2.2);
      const center: Vec3 = shot.focus_anchor
        ? resolveAnchor(shot.focus_anchor, setAnchors, [px, 1.5, pz - 4])
        : giant
          ? [lerp(px, giant.pos[0], 0.45), Math.max(2.2, giant.headPos[1] * 0.4), lerp(pz, giant.pos[2], 0.45)]
          : [px, 1.4, pz - 3.5];
      const rad = lerp(15.5, 11.2, g);
      const ang = lerp(-0.34, 0.24, g);
      pos = orbitPos(center, rad, ang, lerp(8.8, 5.8, g));
      look = [center[0], center[1] + lerp(0.6, 0.1, g), center[2]];
      fov = lerp(50.0, 44.0, g);
      handheldWeight = 0.65;
      break;
    }
    case "colossus_low_angle": {
      // True "Godzilla" extreme low-angle upward tilt framing tiny humans in foreground vs colossal Giant against the sky!
      const colossus =
        actors.reduce<LiveActorAnchor | undefined>(
          (best, a) => (!best || a.scale > best.scale ? a : best),
          undefined
        ) ?? primary;
      const human = actors.find((a) => a.id !== colossus?.id && a.scale <= 1.6);
      const cPos = colossus?.pos ?? [0, 0, -20];
      const cHead = colossus?.headPos ?? [0, 12, -20];
      const cScale = Math.max(2.0, colossus?.scale ?? 6.0);
      const camZ = human ? human.pos[2] + 3.6 : cPos[2] + Math.max(9.5, cScale * 2.15);
      const camX = human ? lerp(human.pos[0] + 1.15, human.pos[0] - 0.75, g) : lerp(-2.2, 1.8, g);
      pos = [camX, lerp(0.95, 1.35, g), lerp(camZ + 1.4, camZ - 0.8, g)];
      // Tilt majestically up from human/waist height toward the colossus's looming face!
      const lookY = lerp(Math.max(2.0, cHead[1] * 0.42), cHead[1] - cScale * 0.15, s);
      look = [lerp(human ? human.pos[0] : cPos[0], cPos[0], 0.72), lookY, cPos[2]];
      fov = lerp(49.0, 43.0, g);
      baseRollDeg = lerp(-1.2, Math.max(-3.5, Math.min(3.5, shot.dutch_deg || 2.2)), g);
      handheldWeight = 1.25;
      break;
    }
    case "crowd_pan_wide": {
      // Wide horizontal Steadicam lateral dolly showcasing bustling/panicking/frozen town crowds across wide arenas!
      const focusCenter: Vec3 = shot.focus_anchor
        ? resolveAnchor(shot.focus_anchor, setAnchors, [px, 1.3, pz - 1.5])
        : [px, chestY + 0.15, pz - 1.2];
      const rad = lerp(9.8, 8.2, g);
      const ang = lerp(-0.42, 0.36, g);
      pos = orbitPos(focusCenter, rad, ang, lerp(1.65, 1.25, g));
      look = [focusCenter[0] + lerp(-0.6, 0.6, g), focusCenter[1] + 0.25, focusCenter[2]];
      fov = lerp(48.0, 44.5, g);
      handheldWeight = 0.85;
      break;
    }
  }

  // --- ORGANIC 4-OCTAVE fBm STEADICAM DRIFT + AIM LAG + FOOTSTEP BOB + TRAUMA IMPULSE ---
  const driftX = fbm1D(tSec, shotSeed + 1.1) * 0.042 * handheldWeight;
  const driftY = fbm1D(tSec * 0.88, shotSeed + 3.7) * 0.030 * handheldWeight;
  const driftZ = fbm1D(tSec * 0.72, shotSeed + 6.3) * 0.022 * handheldWeight;

  // Independent subtle operator aim micro-lag (prevents dead-welded video-game lookAt!)
  const aimDriftX = fbm1D(tSec * 0.78, shotSeed + 11.4) * 0.026 * handheldWeight;
  const aimDriftY = fbm1D(tSec * 0.69, shotSeed + 15.2) * 0.018 * handheldWeight;
  // Subtle organic horizon float (±0.42° breathing roll)
  const horizonFloatDeg = fbm1D(tSec * 0.62, shotSeed + 19.8) * 0.42 * handheldWeight;

  // Natural rhythmic footstep stride bob during walking/tracking camera shots
  const walkBobY = walkBobAmp > 0 ? Math.abs(Math.sin(tSec * 5.6)) * walkBobAmp : 0;
  const walkSwayX = walkBobAmp > 0 ? Math.sin(tSec * 2.8) * walkBobAmp * 0.65 : 0;

  // Multi-octave trauma shake with natural exponential shock decay on snap-zooms!
  const shake = shot.shake_strength ?? 0;
  const shockDecay = shot.camera === "twist_snap_zoom" ? Math.exp(-shotProg * 3.4) : 1.0;
  const trauma = shake * shockDecay;
  const sx = trauma > 0 ? traumaNoise(tSec, shotSeed + 2.3) * trauma * 0.065 : 0;
  const sy = trauma > 0 ? traumaNoise(tSec, shotSeed + 5.9) * trauma * 0.052 : 0;
  const sRollDeg = trauma > 0 ? traumaNoise(tSec * 0.85, shotSeed + 9.1) * trauma * 1.45 : 0;

  let fx = pos[0] + driftX + walkSwayX + sx;
  let fy = Math.max(0.60, pos[1] + driftY + walkBobY + sy);
  let fz = pos[2] + driftZ;

  if (isIndoor) {
    fx = Math.max(-4.35, Math.min(4.35, fx));
    fy = Math.min(4.35, fy);
    fz = Math.max(-9.65, Math.min(9.65, fz));
  }

  const finalLook: Vec3 = [
    look[0] + aimDriftX + sx * 0.35,
    look[1] + aimDriftY + sy * 0.35,
    look[2],
  ];

  return {
    pos: [fx, fy, fz],
    look: finalLook,
    fov,
    rollRad: ((baseRollDeg + horizonFloatDeg + sRollDeg) * Math.PI) / 180,
    focusTarget: [px, chestY, pz],
    focusDistOverride,
  };
}
