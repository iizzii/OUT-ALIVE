/* OUT ALIVE — Articulated 2D Skeletal Cutout Puppet Rig (forward kinematics, deterministic in t).
 *
 * Hierarchy (side view, local space faces RIGHT, y points DOWN, pelvis at origin):
 *   root -> pelvis
 *            |- back_hip -> back_thigh -> back_knee -> back_shin -> back_foot | fin
 *            |- back_shoulder -> back_upper_arm -> back_elbow -> back_forearm -> back_hand
 *            |- torso (shirt / vest / wetsuit / coat + backpack | scuba tank | blanket | life vest)
 *            |    `- neck -> head (skin, hair | helmet | dive mask, headlamp)
 *            |- front_hip -> front_thigh -> front_knee -> front_shin -> front_foot | fin
 *            `- front_shoulder -> front_upper_arm -> front_elbow -> front_forearm -> front_hand (+ prop)
 *
 * Angle convention: a limb direction angle of 0 points straight DOWN, +PI/2 points FORWARD (facing side).
 * Every angle is a pure function of (t, phase): identical t always renders an identical frame.
 * Colour variety only changes clothing / hair / gear — skin tones are always natural (no hue shifts).
 */
(function () {
  "use strict";

  // Clean flat solid-color separation edge (zero heavy comic outlines; matches prop_rig.js)
  const OUTLINE = "rgba(8,12,18,0.48)";
  const SKIN_TONES = ["#F1C9A5", "#E3B08A", "#C99068", "#A8724F", "#8A5A3C", "#6E4630"];
  const HAIR = ["#1E1A17", "#3A2A1E", "#5A3E2A", "#2B2B2B", "#6F5236"];
  const SHIRTS = ["#3B6B8C", "#5B7A5E", "#A65D4B", "#B88A44", "#6E6385", "#4C7B7A", "#7D6E5D", "#8C4E5A"];
  const PANTS = ["#2F3B4A", "#3D3A35", "#4A4F5A", "#2E4038", "#4B3B33", "#38404F"];
  const PACKS = ["#C2553A", "#3E6E9A", "#C9A23C", "#4F7A52", "#7A4F7A"];

  const ADULT = { head: 0.072, neck: 0.034, torso: 0.29, torsoW: 0.165, thigh: 0.245, shin: 0.235, foot: 0.105,
    upper: 0.175, fore: 0.16, hand: 0.038, thighW: 0.112, shinW: 0.088, upperW: 0.082, foreW: 0.066 };
  const CHILD = { head: 0.092, neck: 0.03, torso: 0.27, torsoW: 0.17, thigh: 0.225, shin: 0.215, foot: 0.105,
    upper: 0.165, fore: 0.15, hand: 0.04, thighW: 0.114, shinW: 0.09, upperW: 0.084, foreW: 0.068 };
  const TODDLER = { head: 0.115, neck: 0.028, torso: 0.28, torsoW: 0.19, thigh: 0.20, shin: 0.19, foot: 0.10,
    upper: 0.16, fore: 0.145, hand: 0.045, thighW: 0.125, shinW: 0.10, upperW: 0.09, foreW: 0.074 };

  // ---------------- archetype looks ----------------
  function hashStr(s) {
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }
  function pick(arr, n) { return arr[((n % arr.length) + arr.length) % arr.length]; }
  function shade(hex, k) {
    const c = String(hex).replace("#", "");
    const r = Math.round(clampByte(parseInt(c.slice(0, 2), 16) * k));
    const g = Math.round(clampByte(parseInt(c.slice(2, 4), 16) * k));
    const b = Math.round(clampByte(parseInt(c.slice(4, 6), 16) * k));
    return `rgb(${r},${g},${b})`;
  }
  function clampByte(v) { return Math.max(0, Math.min(255, v)); }

  const ARCHETYPES = ["child_civilian", "adult_civilian", "scuba_diver", "worker_miner", "rescuer_tactical",
    "firefighter", "survivor_wrapped"];

  function makeLook(archetype, assetId, entityId, idx, variety) {
    const seed = hashStr(`${entityId}|${idx}`);
    const v = variety ? idx + (seed % 3) : 0;
    const look = {
      archetype,
      prop: assetId === "child_in_borewell" ? TODDLER : (archetype === "child_civilian" ? CHILD : ADULT),
      heightM: assetId === "child_in_borewell" ? 0.85 : (archetype === "child_civilian" ? 1.30 : 1.75),
      skin: pick(SKIN_TONES, seed % 997),
      hair: pick(HAIR, (seed >> 4) % 991),
      shirt: pick(SHIRTS, v + (variety ? 0 : 0)),
      pants: pick(PANTS, v + (seed >> 9)),
      shoes: "#232A33",
      hand: null,
      headgear: "hair",
      helmet: null,
      headlampMount: false,
      vest: null,
      stripes: null,
      harness: null,
      back: null,          // {color, kind: pack|tank}
      blanket: null,
      lifeVest: null,
      fins: false,
      mask: false,
      tool: null,
    };
    if (archetype === "child_civilian") {
      if (variety && (seed % 3 === 0)) look.back = { color: pick(PACKS, seed >> 3), kind: "pack" };
      if (assetId === "child_walking") look.back = { color: pick(PACKS, idx + 1), kind: "pack" };
    } else if (archetype === "adult_civilian") {
      if (assetId === "hiker_backpack") look.back = { color: "#B65A2E", kind: "pack" };
    } else if (archetype === "scuba_diver") {
      const suit = variety ? pick(["#3E5872", "#3A5168", "#45607A"], idx) : "#3E5872";
      Object.assign(look, { shirt: suit, pants: suit, shoes: "#22303D", hand: "#1F2933", headgear: "mask",
        mask: true, fins: true, headlampMount: true, back: { color: "#E2B23C", kind: "tank" } });
    } else if (archetype === "worker_miner") {
      Object.assign(look, {
        shirt: pick(["#55606D", "#5E5547", "#4C5866", "#635A4E"], v),
        pants: pick(["#3D4652", "#4A4238", "#3A4350"], v),
        vest: pick(["#F08A24", "#D8DC3A", "#F2A13A"], v + 1), stripes: "#EDEFF2",
        hand: "#3A332B", headgear: "helmet", helmet: "#F2C230", headlampMount: true,
      });
      if (assetId === "rathole_miner_digging") look.tool = "pickaxe";
    } else if (archetype === "rescuer_tactical") {
      Object.assign(look, {
        shirt: pick(["#4A5A6A", "#526272", "#46566A"], v), pants: "#36424F", harness: "#E8742A",
        hand: "#2A3038", headgear: "helmet", helmet: pick(["#F2C230", "#E8742A"], v), headlampMount: true,
      });
      if (assetId === "rescuer_flashlight") look.tool = "flashlight";
      if (assetId === "mountaineer_iceaxe") { look.tool = "iceaxe"; look.back = { color: "#B65A2E", kind: "pack" }; }
    } else if (archetype === "firefighter") {
      Object.assign(look, { shirt: "#8C7A55", pants: "#7A6A4A", stripes: "#E8D44A", hand: "#2A2620",
        headgear: "helmet", helmet: "#B3302B", headlampMount: true, back: { color: "#B8C0C8", kind: "tank" } });
    } else if (archetype === "survivor_wrapped") {
      if (assetId === "survivor_foil_blanket") look.blanket = { color: "#C8D0D8", sheen: "#F2F5F8" };
      else if (assetId === "survivor_huddled_blanket") look.blanket = { color: "#7A6A58", sheen: "#9C8B76" };
      else look.lifeVest = "#F07A1E";
    }
    return look;
  }

  // ---------------- procedural animation cycles ----------------
  const TAU2 = Math.PI * 2;
  function smooth(u) { const c = Math.max(0, Math.min(1, u)); return c * c * (3 - 2 * c); }

  function pose(anim, t, ph) {
    const P = { tau: 0, head: 0, rot: 0, ft: 0, fk: 0.05, bt: 0, bk: 0.05, fs: 0.08, fe: 0.15, bs: -0.05, be: 0.15,
      contacts: "feet", tool: 0, impact: false, fins: false };
    if (anim === "walk") {
      const w = TAU2 * 1.7 * t + ph, s = Math.sin(w), c = Math.cos(w);
      Object.assign(P, { tau: 0.06, head: -0.04, ft: 0.42 * s, bt: -0.42 * s,
        fk: 0.1 + 0.6 * Math.max(0, c), bk: 0.1 + 0.6 * Math.max(0, -c),
        fs: -0.38 * s, bs: 0.38 * s, fe: 0.32 + 0.12 * Math.max(0, -s), be: 0.32 + 0.12 * Math.max(0, s) });
    } else if (anim === "run") {
      const w = TAU2 * 2.6 * t + ph, s = Math.sin(w), c = Math.cos(w);
      Object.assign(P, { tau: 0.3, head: -0.25, ft: 0.75 * s + 0.15, bt: -0.75 * s + 0.15,
        fk: 0.25 + 1.25 * Math.max(0, c), bk: 0.25 + 1.25 * Math.max(0, -c),
        fs: -0.8 * s, bs: 0.8 * s, fe: 1.5, be: 1.5 });
    } else if (anim === "stand") {
      const b = Math.sin(TAU2 * 0.23 * t + ph);
      Object.assign(P, { tau: 0.02 + 0.012 * b, head: 0.14 * Math.sin(TAU2 * 0.09 * t + ph * 1.7),
        ft: -0.03, bt: 0.05, fk: 0.05, bk: 0.06, fs: 0.1 + 0.03 * b, bs: -0.06, fe: 0.18 + 0.04 * b, be: 0.16 });
    } else if (anim === "sit" || anim === "huddle") {
      const breathe = Math.sin(TAU2 * 0.28 * t + ph);
      const glance = smooth((Math.sin(TAU2 * 0.06 * t + ph * 2.3) - 0.55) * 4);
      const shiver = anim === "huddle" ? 0.018 * Math.sin(TAU2 * 3.4 * t + ph * 5) : 0;
      Object.assign(P, { tau: 0.24 + 0.025 * breathe + shiver, head: 0.18 - 0.42 * glance,
        ft: 1.9, bt: 1.8, fk: 2.8, bk: 2.7, fs: 0.5 + 0.03 * breathe, bs: 0.42, fe: 0.5, be: 0.55,
        contacts: "seat" });
    } else if (anim === "crouch") {
      const breathe = Math.sin(TAU2 * 0.3 * t + ph);
      Object.assign(P, { tau: 0.5 + 0.02 * breathe, head: -0.35 + 0.1 * Math.sin(TAU2 * 0.07 * t + ph),
        ft: 1.05, fk: 1.95, bt: 0.62, bk: 1.85, fs: 0.55, fe: 0.95, bs: 0.35, be: 0.9 });
    } else if (anim === "kneel") {
      const b = Math.sin(TAU2 * 0.3 * t + ph);
      Object.assign(P, { tau: 0.2 + 0.02 * b, head: 0.25, ft: 1.45, fk: 1.5, bt: 0.05, bk: 1.6,
        fs: 0.95 + 0.08 * b, fe: 0.55, bs: 0.7, be: 0.7, contacts: "kneel" });
    } else if (anim === "crawl" || anim === "crawl_idle") {
      const amp = anim === "crawl" ? 1 : 0.15;
      const w = TAU2 * 1.1 * t + ph, s = Math.sin(w) * amp;
      Object.assign(P, { tau: 1.35, head: -0.85, ft: 0.12 + 0.32 * s, bt: 0.12 - 0.32 * s, fk: 1.55, bk: 1.55,
        fs: -1.35 + 0.1 - 0.32 * s, bs: -1.35 + 0.1 + 0.32 * s, fe: 0.08, be: 0.08, contacts: "crawl" });
    } else if (anim === "swim") {
      const w = TAU2 * 1.6 * t + ph, s = Math.sin(w);
      Object.assign(P, { rot: 1.42, head: -1.15, tau: 0, ft: 0.24 * s, bt: -0.24 * s,
        fk: 0.25 + 0.3 * Math.max(0, Math.sin(w - 0.9)), bk: 0.25 + 0.3 * Math.max(0, -Math.sin(w - 0.9)),
        fs: Math.PI - 0.18 + 0.12 * Math.sin(TAU2 * 0.4 * t + ph), fe: 0.12, bs: 0.3, be: 0.35,
        contacts: "center", fins: true });
    } else if (anim === "swim_guided") {
      const w = TAU2 * 1.2 * t + ph, s = Math.sin(w);
      Object.assign(P, { rot: 1.32, head: -0.9, ft: 0.1 * s + 0.1, bt: -0.1 * s + 0.1, fk: 0.35, bk: 0.4,
        fs: 2.55 + 0.06 * s, fe: 0.25, bs: 0.25, be: 1.3, contacts: "center" });
    } else if (anim === "tread") {
      const w = TAU2 * 1.3 * t + ph, s = Math.sin(w);
      Object.assign(P, { tau: 0.05, head: -0.2, ft: 0.35 * s + 0.2, bt: -0.35 * s + 0.2, fk: 0.6, bk: 0.6,
        fs: 2.7 + 0.3 * Math.sin(5 * t + ph), fe: 0.45, bs: 0.9 + 0.3 * s, be: 0.6, contacts: "center" });
    } else if (anim === "wave") {
      const w = 4.6 * t + ph;
      const side = Math.sin(ph * 1.9) > 0 ? 1 : 0;
      Object.assign(P, { tau: 0.02 * Math.sin(w * 0.4), head: -0.26 + 0.08 * Math.sin(w * 0.3), ft: -0.04, bt: 0.07,
        fk: 0.05, bk: 0.07, fs: 2.65 + 0.32 * Math.sin(w), fe: 0.38 + 0.34 * Math.sin(w + 1.0),
        bs: side ? 2.45 + 0.22 * Math.sin(w + 1.4) : -0.08, be: side ? 0.45 : 0.22 });
    } else if (anim === "brace_cold") {
      // Arms crossed/braced around chest against freezing wind + subtle shiver + independent glance
      const shiver = 0.024 * Math.sin(TAU2 * 4.2 * t + ph * 3.7);
      const glance = 0.18 * Math.sin(TAU2 * 0.11 * t + ph * 2.1);
      Object.assign(P, { tau: 0.12 + shiver, head: 0.16 + glance, ft: -0.05, bt: 0.08, fk: 0.12, bk: 0.14,
        fs: 0.35 + shiver, fe: 1.85, bs: 0.22 - shiver, be: 1.75 });
    } else if (anim === "help_other") {
      // Leaning forward slightly with one arm extended steadying a neighbor
      const sway = Math.sin(TAU2 * 0.32 * t + ph);
      Object.assign(P, { tau: 0.16 + 0.03 * sway, head: -0.08 + 0.1 * sway, ft: 0.10, bt: -0.14, fk: 0.14, bk: 0.10,
        fs: 1.25 + 0.12 * sway, fe: 0.35, bs: 0.42, be: 0.65 });
    } else if (anim === "sit_raft") {
      // Seated inside a life raft / rescue boat with upper torso + life vest clearly above the rim
      const bob = Math.sin(TAU2 * 0.42 * t + ph);
      const lookDir = 0.22 * Math.sin(TAU2 * 0.12 * t + ph * 2.3);
      Object.assign(P, { tau: 0.10 + 0.04 * bob, head: -0.12 + lookDir, ft: 1.55, bt: 1.48, fk: 1.85, bk: 1.80,
        fs: 0.72 + 0.10 * bob, fe: 0.95, bs: 0.55, be: 1.1, contacts: "seat" });
    } else if (anim === "step_board") {
      // Careful stepping/climbing transfer across a rescue rope or boat gunwale
      const w = TAU2 * 1.35 * t + ph, s = Math.sin(w), c = Math.cos(w);
      Object.assign(P, { tau: 0.18, head: -0.12, ft: 0.52 * s + 0.12, bt: -0.46 * s + 0.12,
        fk: 0.28 + 0.75 * Math.max(0, c), bk: 0.28 + 0.75 * Math.max(0, -c),
        fs: 1.35 + 0.18 * s, fe: 0.45, bs: 0.75 - 0.18 * s, be: 0.65 });
    } else if (anim === "dig") {
      const w = TAU2 * 1.1 * t + ph, s = Math.sin(w);
      Object.assign(P, { tau: 0.55 + 0.1 * s, head: 0.2, ft: 1.4, fk: 1.5, bt: 0.05, bk: 1.6,
        fs: 1.7 + 0.95 * s, fe: 0.28, bs: 1.5 + 0.95 * s, be: 0.38, contacts: "kneel", tool: 1, impact: s < -0.88 });
    } else if (anim === "climb") {
      const w = TAU2 * 1.0 * t + ph, s = Math.sin(w);
      Object.assign(P, { tau: 0.05, head: -0.3, fs: 2.85 + 0.22 * s, bs: 2.85 - 0.22 * s,
        fe: 0.25 + 0.4 * Math.max(0, s), be: 0.25 + 0.4 * Math.max(0, -s),
        ft: 0.55 + 0.5 * Math.max(0, s), bt: 0.55 + 0.5 * Math.max(0, -s), fk: 1.1, bk: 1.1, contacts: "center" });
    } else if (anim === "arms_up") {
      const b = Math.sin(TAU2 * 0.5 * t + ph);
      Object.assign(P, { tau: 0.0, head: -0.25 + 0.05 * b, ft: 0.02, bt: -0.02, fk: 0.04, bk: 0.04,
        fs: 3.0 + 0.05 * b, bs: 2.92 - 0.05 * b, fe: 0.1, be: 0.12, contacts: "center" });
    } else if (anim === "lie") {
      const b = Math.sin(TAU2 * 0.25 * t + ph);
      Object.assign(P, { rot: 1.5, head: -0.1, ft: 0.04, bt: -0.04, fk: 0.06, bk: 0.08, fs: 0.15 + 0.03 * b,
        bs: 0.1, fe: 0.2, be: 0.2, contacts: "center" });
    } else if (anim === "pull") {
      const w = TAU2 * 0.8 * t + ph, s = Math.sin(w);
      Object.assign(P, { tau: -0.32 - 0.06 * s, head: 0.15, ft: 0.45, fk: 0.25, bt: -0.25, bk: 0.12,
        fs: 1.35 + 0.15 * s, fe: 0.2 + 0.25 * Math.max(0, s), bs: 1.25 + 0.15 * s, be: 0.3 });
    }
    return P;
  }

  // ---------------- forward kinematics ----------------
  function dirDown(a) { return [Math.sin(a), Math.cos(a)]; }
  function add(p, d, len) { return [p[0] + d[0] * len, p[1] + d[1] * len]; }
  function rotate(p, ang) {
    const c = Math.cos(ang), s = Math.sin(ang);
    return [p[0] * c - p[1] * s, p[0] * s + p[1] * c];
  }

  function solve(look, P, H) {
    const pr = look.prop;
    const L = (k) => pr[k] * H;
    const pelvis = [0, 0];
    const up = [Math.sin(P.tau), -Math.cos(P.tau)];
    const shoulder = add(pelvis, up, L("torso"));
    const neckTop = add(shoulder, up, L("neck"));
    const headDir = [Math.sin(P.tau + P.head), -Math.cos(P.tau + P.head)];
    const head = add(neckTop, headDir, L("head") * 0.92);
    const leg = (thighA, kneeBend) => {
      const knee = add(pelvis, dirDown(thighA), L("thigh"));
      const shinA = thighA - kneeBend;
      const ankle = add(knee, dirDown(shinA), L("shin"));
      const toe = add(ankle, dirDown(shinA + Math.PI / 2 * 0.95), L("foot"));
      return { hip: pelvis, knee, ankle, toe, shinA };
    };
    const arm = (shA, elbowBend) => {
      const a1 = P.tau + shA;
      const elbow = add(shoulder, dirDown(a1), L("upper"));
      const a2 = a1 + elbowBend;
      const wrist = add(elbow, dirDown(a2), L("fore"));
      return { shoulder, elbow, wrist, a2 };
    };
    const J = {
      pelvis, shoulder, neckTop, head, headAng: P.tau + P.head,
      fl: leg(P.ft, P.fk), bl: leg(P.bt, P.bk), fa: arm(P.fs, P.fe), ba: arm(P.bs, P.be),
    };
    if (P.rot) {
      const r = (p) => rotate(p, P.rot);
      for (const k of ["shoulder", "neckTop", "head"]) J[k] = r(J[k]);
      for (const limb of [J.fl, J.bl]) for (const k of ["hip", "knee", "ankle", "toe"]) limb[k] = r(limb[k]);
      for (const limb of [J.fa, J.ba]) for (const k of ["shoulder", "elbow", "wrist"]) limb[k] = r(limb[k]);
      J.headAng += P.rot;
      J.fl.shinA += P.rot; J.bl.shinA += P.rot; J.fa.a2 += P.rot; J.ba.a2 += P.rot;
    }
    return J;
  }

  function allPoints(J) {
    return [J.pelvis, J.shoulder, J.neckTop, J.head, J.fl.knee, J.fl.ankle, J.fl.toe, J.bl.knee, J.bl.ankle, J.bl.toe,
      J.fa.elbow, J.fa.wrist, J.ba.elbow, J.ba.wrist];
  }

  // Ground offset so the right contact points sit exactly on the floor (y = 0 in output space)
  function groundShift(J, P, look, H, slopeLocal) {
    const pr = look.prop;
    if (P.contacts === "center") {
      const pts = allPoints(J);
      const ys = pts.map((p) => p[1]);
      return -(Math.min(...ys) + Math.max(...ys)) / 2;
    }
    const sl = Number(slopeLocal || 0);
    // On ramps the contact point that sits lowest RELATIVE TO THE SLOPE touches the ground (ankles flush on y(x))
    const rel = (p, extra) => p[1] + extra - sl * p[0];
    let lowest;
    if (P.contacts === "seat") lowest = Math.max(pr.torsoW * H * 0.45, rel(J.fl.ankle, pr.shinW * H * 0.5), rel(J.bl.ankle, pr.shinW * H * 0.5));
    else if (P.contacts === "crawl") lowest = Math.max(rel(J.fl.knee, 0), rel(J.bl.knee, 0), rel(J.fa.wrist, 0), rel(J.ba.wrist, 0)) + pr.shinW * H * 0.5;
    else if (P.contacts === "kneel") lowest = Math.max(rel(J.bl.knee, pr.shinW * H * 0.5), rel(J.fl.ankle, pr.shinW * H * 0.55));
    else lowest = Math.max(rel(J.fl.ankle, 0), rel(J.bl.ankle, 0), rel(J.fl.toe, 0), rel(J.bl.toe, 0)) + pr.shinW * H * 0.55;
    return -lowest;
  }

  // ---------------- drawing ----------------
  function seg(ctx, a, b, w, fill, olw) {
    ctx.lineCap = "round";
    ctx.strokeStyle = OUTLINE;
    ctx.lineWidth = w + olw * 2;
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    ctx.strokeStyle = fill;
    ctx.lineWidth = w;
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    // pale rim highlight keeps limbs readable in dark caves / water
    ctx.strokeStyle = "rgba(255,255,255,0.20)";
    ctx.lineWidth = Math.max(1, w * 0.22);
    const off = w * 0.24;
    ctx.beginPath(); ctx.moveTo(a[0] - off * 0.4, a[1] - off); ctx.lineTo(b[0] - off * 0.4, b[1] - off); ctx.stroke();
  }
  function dot(ctx, p, r, fill, olw) {
    ctx.fillStyle = OUTLINE;
    ctx.beginPath(); ctx.arc(p[0], p[1], r + olw, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = fill;
    ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, Math.PI * 2); ctx.fill();
  }
  function perp(a, b, len) {
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const n = Math.hypot(dx, dy) || 1;
    return [-dy / n * len, dx / n * len];
  }

  function drawLeg(ctx, leg, look, H, back, P) {
    const pr = look.prop;
    const k = back ? 0.78 : 1;
    const ol = Math.max(0.7, H * 0.005);
    seg(ctx, leg.hip, leg.knee, pr.thighW * H, shade(look.pants, k), ol);
    seg(ctx, leg.knee, leg.ankle, pr.shinW * H, shade(look.pants, k * 0.96), ol);
    if (look.fins && P.fins !== false) {
      const finTip = add(leg.ankle, dirDown(leg.shinA + 0.25), pr.foot * H * 2.1);
      seg(ctx, leg.ankle, finTip, pr.shinW * H * 0.9, shade("#2A3F55", k), ol);
    } else {
      seg(ctx, leg.ankle, leg.toe, pr.shinW * H * 1.0, shade(look.shoes, k), ol);
    }
  }
  function drawArm(ctx, arm, look, H, back) {
    const pr = look.prop;
    const k = back ? 0.78 : 1;
    const ol = Math.max(0.7, H * 0.005);
    const sleeve = look.blanket ? look.blanket.color : look.shirt;
    seg(ctx, arm.shoulder, arm.elbow, pr.upperW * H, shade(sleeve, k), ol);
    seg(ctx, arm.elbow, arm.wrist, pr.foreW * H, shade(look.archetype === "scuba_diver" ? look.shirt : look.skin, k), ol);
    dot(ctx, arm.wrist, pr.hand * H, shade(look.hand || look.skin, k), ol * 0.8);
  }
  function drawTorso(ctx, J, look, H) {
    const pr = look.prop;
    const ol = Math.max(0.7, H * 0.005);
    const w = pr.torsoW * H;
    const bp = perp(J.pelvis, J.shoulder, w * 0.62);
    // back-mounted gear sits behind the torso (towards -forward)
    if (look.back) {
      const a = [J.pelvis[0] - bp[0] * 1.05 + (J.shoulder[0] - J.pelvis[0]) * 0.18, J.pelvis[1] - bp[1] * 1.05 + (J.shoulder[1] - J.pelvis[1]) * 0.18];
      const b = [J.shoulder[0] - bp[0] * 1.05, J.shoulder[1] - bp[1] * 1.05];
      seg(ctx, a, b, w * (look.back.kind === "tank" ? 0.72 : 0.85), look.back.color, ol);
    }
    seg(ctx, J.pelvis, J.shoulder, w, look.shirt, ol);
    // soft form shading on the back half of the torso + a collar line for a clear silhouette
    ctx.strokeStyle = "rgba(0,0,0,0.22)"; ctx.lineCap = "round"; ctx.lineWidth = w * 0.38;
    ctx.beginPath();
    ctx.moveTo(J.pelvis[0] - bp[0] * 0.48, J.pelvis[1] - bp[1] * 0.48);
    ctx.lineTo(J.shoulder[0] - bp[0] * 0.48, J.shoulder[1] - bp[1] * 0.48);
    ctx.stroke();
    if (look.vest) {
      const a = [J.pelvis[0] + (J.shoulder[0] - J.pelvis[0]) * 0.12, J.pelvis[1] + (J.shoulder[1] - J.pelvis[1]) * 0.12];
      const b = [J.pelvis[0] + (J.shoulder[0] - J.pelvis[0]) * 0.92, J.pelvis[1] + (J.shoulder[1] - J.pelvis[1]) * 0.92];
      ctx.strokeStyle = look.vest; ctx.lineCap = "round"; ctx.lineWidth = w * 0.86;
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    }
    if (look.stripes) {
      for (const f of [0.38, 0.62]) {
        const c = [J.pelvis[0] + (J.shoulder[0] - J.pelvis[0]) * f, J.pelvis[1] + (J.shoulder[1] - J.pelvis[1]) * f];
        ctx.strokeStyle = look.stripes; ctx.lineWidth = Math.max(1.5, w * 0.12);
        ctx.beginPath(); ctx.moveTo(c[0] - bp[0] * 0.75, c[1] - bp[1] * 0.75); ctx.lineTo(c[0] + bp[0] * 0.75, c[1] + bp[1] * 0.75); ctx.stroke();
      }
    }
    if (look.harness) {
      ctx.strokeStyle = look.harness; ctx.lineWidth = Math.max(1.5, w * 0.13);
      const top = [J.shoulder[0] + bp[0] * 0.4, J.shoulder[1] + bp[1] * 0.4];
      const bot = [J.pelvis[0] - bp[0] * 0.5, J.pelvis[1] - bp[1] * 0.5];
      ctx.beginPath(); ctx.moveTo(top[0], top[1]); ctx.lineTo(bot[0], bot[1]); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(J.pelvis[0] - bp[0], J.pelvis[1] - bp[1]); ctx.lineTo(J.pelvis[0] + bp[0], J.pelvis[1] + bp[1]); ctx.stroke();
    }
    if (look.lifeVest) {
      seg(ctx, [J.pelvis[0] + (J.shoulder[0] - J.pelvis[0]) * 0.3, J.pelvis[1] + (J.shoulder[1] - J.pelvis[1]) * 0.3], J.shoulder, w * 1.08, look.lifeVest, ol);
    }
  }
  function drawBlanket(ctx, J, look, H) {
    if (!look.blanket) return;
    const ol = Math.max(0.7, H * 0.005);
    const pts = [J.shoulder, J.fl.knee, J.bl.knee, J.pelvis];
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const rx = (Math.max(...xs) - Math.min(...xs)) / 2 + look.prop.torsoW * H * 0.7;
    const ry = (Math.max(...ys) - Math.min(...ys)) / 2 + look.prop.torsoW * H * 0.4;
    ctx.fillStyle = OUTLINE;
    ctx.beginPath(); ctx.ellipse(cx, cy, rx + ol, ry + ol, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = look.blanket.color;
    ctx.beginPath(); ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = look.blanket.sheen; ctx.lineWidth = Math.max(1.5, H * 0.012);
    ctx.beginPath(); ctx.ellipse(cx - rx * 0.2, cy - ry * 0.2, rx * 0.55, ry * 0.5, -0.4, Math.PI * 1.05, Math.PI * 1.6); ctx.stroke();
  }
  function drawHead(ctx, J, look, H) {
    const pr = look.prop;
    const ol = Math.max(0.7, H * 0.005);
    const r = pr.head * H;
    seg(ctx, J.shoulder, J.neckTop, pr.upperW * H * 0.8, look.skin, ol);
    dot(ctx, J.head, r, look.skin, ol);
    const a = J.headAng;
    const fwd = [Math.cos(a), Math.sin(a)];       // facing direction of the face
    const upv = [Math.sin(a), -Math.cos(a)];
    if (look.headgear === "hair") {
      ctx.fillStyle = look.hair;
      ctx.beginPath();
      ctx.arc(J.head[0], J.head[1], r * 1.02, a - Math.PI * 1.05, a - 0.05);
      ctx.closePath(); ctx.fill();
    } else if (look.headgear === "helmet") {
      ctx.fillStyle = OUTLINE;
      ctx.beginPath(); ctx.arc(J.head[0], J.head[1], r * 1.14 + ol, a - Math.PI, a); ctx.closePath(); ctx.fill();
      ctx.fillStyle = look.helmet;
      ctx.beginPath(); ctx.arc(J.head[0], J.head[1], r * 1.14, a - Math.PI, a); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = look.helmet; ctx.lineWidth = Math.max(2, r * 0.22); ctx.lineCap = "round";
      ctx.beginPath(); ctx.moveTo(J.head[0] - fwd[0] * r * 1.2, J.head[1] - fwd[1] * r * 1.2);
      ctx.lineTo(J.head[0] + fwd[0] * r * 1.45, J.head[1] + fwd[1] * r * 1.45); ctx.stroke();
    } else if (look.headgear === "mask") {
      ctx.fillStyle = "#1F2C3A";
      ctx.beginPath(); ctx.arc(J.head[0], J.head[1], r * 1.06, a - Math.PI * 1.1, a + 0.1); ctx.closePath(); ctx.fill();
      const m = [J.head[0] + fwd[0] * r * 0.55, J.head[1] + fwd[1] * r * 0.55];
      ctx.fillStyle = OUTLINE;
      ctx.beginPath(); ctx.ellipse(m[0], m[1], r * 0.62 + ol, r * 0.5 + ol, a, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#8FD3F0";
      ctx.beginPath(); ctx.ellipse(m[0], m[1], r * 0.62, r * 0.5, a, 0, Math.PI * 2); ctx.fill();
    }
    let lamp = null;
    if (look.headlampMount) {
      lamp = [J.head[0] + fwd[0] * r * 0.85 + upv[0] * r * 0.55, J.head[1] + fwd[1] * r * 0.85 + upv[1] * r * 0.55];
      dot(ctx, lamp, r * 0.2, "#FFF6D0", ol * 0.6);
    }
    return lamp;
  }
  function drawTool(ctx, J, look, H, P) {
    if (!look.tool) return null;
    const ol = Math.max(0.7, H * 0.005);
    const w = J.fa.wrist;
    const d = dirDown(J.fa.a2);
    if (look.tool === "pickaxe" || look.tool === "iceaxe") {
      const tip = add(w, d, H * 0.3);
      seg(ctx, w, tip, H * 0.022, "#7A5A3A", ol * 0.7);
      const p = [-d[1], d[0]];
      seg(ctx, [tip[0] - p[0] * H * 0.09, tip[1] - p[1] * H * 0.09], [tip[0] + p[0] * H * 0.11, tip[1] + p[1] * H * 0.11], H * 0.03, "#8E99A6", ol * 0.7);
      return { tip, impact: Boolean(P.impact) };
    }
    if (look.tool === "flashlight") {
      const tip = add(w, d, H * 0.08);
      seg(ctx, w, tip, H * 0.03, "#3A4350", ol * 0.7);
      return { tip, beamAng: J.fa.a2 };
    }
    return null;
  }

  /**
   * Draw a puppet. (x, y) is the floor contact point for grounded poses or the body centre otherwise.
   * Returns world-space joints (head, headAng, hands, lamp, tool tip, bbox) for lights, tethers & telemetry.
   */
  function draw(ctx, look, anim, t, phase, x, y, H, facing, alpha, slope) {
    const P = pose(anim, t, phase);
    const J = solve(look, P, H);
    const dy = groundShift(J, P, look, H, Number(slope || 0) * facing);
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.translate(x, y + dy);
    ctx.scale(facing, 1);
    ctx.lineJoin = "round";
    drawArm(ctx, J.ba, look, H, true);
    drawLeg(ctx, J.bl, look, H, true, P);
    drawTorso(ctx, J, look, H);
    drawLeg(ctx, J.fl, look, H, false, P);
    drawBlanket(ctx, J, look, H);
    const lampLocal = drawHead(ctx, J, look, H);
    const tool = drawTool(ctx, J, look, H, P);
    drawArm(ctx, J.fa, look, H, false);
    ctx.restore();

    const toWorld = (p) => [x + p[0] * facing, y + dy + p[1]];
    const pts = allPoints(J).map(toWorld);
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const pad = look.prop.head * H;
    const headAngWorld = facing > 0 ? J.headAng : Math.PI - J.headAng;
    return {
      head: toWorld(J.head),
      headAng: headAngWorld,
      lamp: lampLocal ? toWorld(lampLocal) : null,
      frontHand: toWorld(J.fa.wrist),
      backHand: toWorld(J.ba.wrist),
      tool: tool ? { tip: toWorld(tool.tip), impact: tool.impact, beamAng: tool.beamAng !== undefined ? (facing > 0 ? tool.beamAng : -tool.beamAng) : null } : null,
      bbox: [Math.min(...xs) - pad, Math.min(...ys) - pad, Math.max(...xs) + pad, Math.max(...ys) + pad],
      angles: [P.ft, P.fk, P.fs, P.fe, P.head, P.tau].map((v) => Math.round((v * 180 / Math.PI) * 10) / 10),
    };
  }

  window.PuppetRig = { ARCHETYPES, makeLook, pose, draw, SKIN_TONES };
})();
