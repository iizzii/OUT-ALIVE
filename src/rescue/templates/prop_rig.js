/* OUT ALIVE — Unified Flat Solid-Color Procedural Prop & Vehicle Engine (prop_rig.js).
 *
 * Style contract (matches puppet_rig.js 100%):
 *   * Minimalist flat solid fills + 1-2 subtle shade planes (lit top / darker belly)
 *   * Crisp glowing windows / beacons / volumetric light cones
 *   * ZERO sketchy comic outlines, ZERO rivets/textures, ZERO text/logos
 *   * All directional assets face RIGHT natively (mirrored cleanly via facing = -1)
 *   * Real-world physical metrics in meters (METRICS) + named deck/raft attachment anchors
 */
(function () {
  "use strict";

  // Real-world canonical dimensions in meters (w = length/width, h = height)
  const METRICS = {
    // Aviation
    airliner_plane:          { w: 36.0, h: 11.5, kind: "air" },
    airliner_ditched:        { w: 36.0, h: 11.5, kind: "vessel" },
    plane_wreck:             { w: 22.0, h: 5.5,  kind: "ground" },
    helicopter:              { w: 12.5, h: 3.8,  kind: "air" },
    helicopter_hoist:        { w: 12.5, h: 7.4,  kind: "air" },
    bird_flock:              { w: 9.0,  h: 4.5,  kind: "air" },
    // Maritime
    commuter_ferry:          { w: 22.0, h: 6.5,  kind: "vessel" },
    coast_guard_boat:        { w: 16.0, h: 5.2,  kind: "vessel" },
    cargo_ship:              { w: 55.0, h: 16.0, kind: "vessel" },
    rescue_boat:             { w: 5.0,  h: 1.5,  kind: "vessel" },
    life_raft:               { w: 4.5,  h: 1.1,  kind: "vessel" },
    wooden_canoe:            { w: 4.6,  h: 0.9,  kind: "vessel" },
    // Road & Heavy Rescue
    ambulance:               { w: 6.0,  h: 2.5,  kind: "land_vehicle" },
    fire_truck:              { w: 9.0,  h: 3.1,  kind: "land_vehicle" },
    sedan_car:               { w: 4.6,  h: 1.5,  kind: "land_vehicle" },
    winch_truck:             { w: 8.5,  h: 3.4,  kind: "land_vehicle" },
    excavator:               { w: 8.2,  h: 3.6,  kind: "land_vehicle" },
    auger_drill:             { w: 6.5,  h: 2.3,  kind: "ground" },
    drill_rig_vertical:      { w: 4.2,  h: 11.0, kind: "ground" },
    rescue_capsule:          { w: 1.15, h: 3.2,  kind: "ground" },
    rescue_tripod:           { w: 3.2,  h: 3.4,  kind: "ground" },
    water_pump_hose:         { w: 3.0,  h: 1.7,  kind: "ground" },
    steel_pipe:              { w: 4.5,  h: 1.1,  kind: "ground" },
    mine_cart:               { w: 2.4,  h: 1.5,  kind: "ground" },
    crane_hook:              { w: 1.4,  h: 2.2,  kind: "ground" },
    jackhammer_drill:        { w: 0.85, h: 1.45, kind: "ground" },
    mine_cage_platform:      { w: 2.6,  h: 3.0,  kind: "ground" },
    // Base & Medical
    command_tent:            { w: 5.5,  h: 3.2,  kind: "ground" },
    floodlight_tower:        { w: 2.4,  h: 6.2,  kind: "ground" },
    gurney_rolling:          { w: 2.3,  h: 1.3,  kind: "ground" },
    stretcher_board:         { w: 2.2,  h: 0.85, kind: "ground" },
    basecamp_tent:           { w: 3.4,  h: 1.9,  kind: "ground" },
    oxygen_tank_rack:        { w: 1.8,  h: 1.9,  kind: "ground" },
    generator_unit:          { w: 2.2,  h: 1.5,  kind: "ground" },
    rope_coil_guideline:     { w: 1.0,  h: 0.55, kind: "ground" },
    airplane_seat_row:       { w: 2.4,  h: 1.2,  kind: "ground" },
    rescue_dog:              { w: 1.25, h: 0.85, kind: "ground" },
    // Hazards & Terrain
    rock_boulder:            { w: 2.8,  h: 2.2,  kind: "ground" },
    rubble_pile:             { w: 6.5,  h: 3.2,  kind: "ground" },
    collapsed_slab:          { w: 10.0, h: 5.5,  kind: "ground" },
    collapsed_beam:          { w: 5.0,  h: 1.4,  kind: "ground" },
    steel_rebar:             { w: 2.8,  h: 2.0,  kind: "ground" },
    avalanche_debris:        { w: 8.5,  h: 3.2,  kind: "ground" },
    flame_cluster:           { w: 3.6,  h: 3.4,  kind: "ground" },
    suburban_houses:         { w: 14.0, h: 6.5,  kind: "backdrop" },
    city_building:           { w: 14.0, h: 24.0, kind: "backdrop" },
    mountain_ridge:          { w: 26.0, h: 12.0, kind: "backdrop" },
    tree_fallen:             { w: 6.5,  h: 2.2,  kind: "backdrop" },
    jungle_canopy:           { w: 14.0, h: 9.0,  kind: "backdrop" },
    glacier_crevasse:        { w: 12.0, h: 9.0,  kind: "backdrop" },
    canyon_walls_slot:       { w: 12.0, h: 16.0, kind: "backdrop" },
    shore_pier:              { w: 16.0, h: 3.5,  kind: "ground" },
  };

  // Seamless aliases from earlier naming conventions -> canonical flat vector renderers
  const ALIASES = {
    airliner_ditched_floating: "airliner_ditched",
    plane_fuselage_wreck: "plane_wreck",
    helicopter_hoist_litter: "helicopter_hoist",
    life_raft_orange: "life_raft",
    rock_debris_pile: "rubble_pile",
    collapsed_slab_building: "collapsed_slab",
    jungle_canopy_trees: "jungle_canopy",
    rescue_pipe_segment: "steel_pipe",
    capsule_with_miner: "rescue_capsule",
    rescue_litter_basket: "stretcher_board",
    survivor_on_wheeled_stretcher: "gurney_rolling",
  };

  function resolveId(id) {
    const s = String(id || "");
    return ALIASES[s] || s;
  }

  function has(id) {
    return Boolean(METRICS[resolveId(id)]);
  }

  function metrics(id) {
    return METRICS[resolveId(id)] || { w: 3.0, h: 2.0, kind: "ground" };
  }

  // Named world-space attachment anchors so survivors stand on wing_deck / lower_boarding_deck, NEVER on roofs
  function anchors(id, x, y, w, h, facing, pitch, sinkY) {
    const cid = resolveId(id);
    const f = facing < 0 ? -1 : 1;
    const sy = Number(sinkY || 0);
    const by = y + sy;
    if (cid === "airliner_ditched") {
      // Flat horizontal wing platform sits ~1.0m above waterline (0.087 * 11.5m), well below fuselage roof (0.37*h)
      const wingY = by - h * 0.092;
      return {
        wing_deck: { x0: x - w * 0.24, x1: x + w * 0.21, y: wingY },
        raft_anchor: { x: x - f * w * 0.34, y: y },
        roof_y: by - h * 0.37,
        tail_top_y: by - h,
        kind: "airliner",
      };
    }
    if (cid === "commuter_ferry") {
      // Lower open bow/side boarding deck sits ~1.6m above waterline (0.246 * 6.5m); cabin roof at 0.80*h
      const xA = f > 0 ? x + w * 0.04 : x - w * 0.44;
      const xB = f > 0 ? x + w * 0.44 : x - w * 0.04;
      return {
        lower_boarding_deck: { x0: xA, x1: xB, y: by - h * 0.245 },
        roof_y: by - h * 0.80,
        kind: "ferry",
      };
    }
    if (cid === "coast_guard_boat") {
      const xA = f > 0 ? x + w * 0.02 : x - w * 0.43;
      const xB = f > 0 ? x + w * 0.43 : x - w * 0.02;
      return {
        lower_boarding_deck: { x0: xA, x1: xB, y: by - h * 0.26 },
        roof_y: by - h * 0.82,
        kind: "boat",
      };
    }
    if (cid === "cargo_ship") {
      return {
        lower_boarding_deck: { x0: x - w * 0.28, x1: x + w * 0.34, y: by - h * 0.35 },
        roof_y: by - h * 0.88,
        kind: "ship",
      };
    }
    if (cid === "rescue_boat") {
      return {
        lower_boarding_deck: { x0: x - w * 0.30, x1: x + w * 0.30, y: by - h * 0.32 },
        roof_y: by - h * 0.95,
        kind: "boat",
      };
    }
    if (cid === "life_raft") {
      return {
        lower_boarding_deck: { x0: x - w * 0.34, x1: x + w * 0.34, y: by - h * 0.22 },
        roof_y: by - h * 1.15,
        kind: "raft",
      };
    }
    if (cid === "wooden_canoe") {
      return {
        lower_boarding_deck: { x0: x - w * 0.28, x1: x + w * 0.28, y: by - h * 0.22 },
        roof_y: by - h * 1.1,
        kind: "boat",
      };
    }
    if (cid === "shore_pier") {
      return {
        pier_deck: { x0: x - w * 0.5, x1: x + w * 0.5, y: y - h },
        roof_y: y - h,
        kind: "pier",
      };
    }
    return null;
  }

  // ---------------- flat geometry primitives ----------------
  function rrect(ctx, x, y, w, h, r, fill) {
    ctx.fillStyle = fill;
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, r);
    ctx.fill();
  }
  function poly(ctx, pts, fill) {
    ctx.fillStyle = fill;
    ctx.beginPath();
    for (let i = 0; i < pts.length; i++) {
      if (i === 0) ctx.moveTo(pts[i][0], pts[i][1]);
      else ctx.lineTo(pts[i][0], pts[i][1]);
    }
    ctx.closePath();
    ctx.fill();
  }
  function wheel(ctx, cx, cy, r) {
    ctx.fillStyle = "#141A22";
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "#526070";
    ctx.beginPath(); ctx.arc(cx, cy, r * 0.45, 0, Math.PI * 2); ctx.fill();
  }
  function glowDot(ctx, cx, cy, r, col) {
    const g = ctx.createRadialGradient(cx, cy, 1, cx, cy, r);
    g.addColorStop(0, col);
    g.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = g;
    ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill();
  }
  function lightCone(ctx, ox, oy, ang, len, half, color) {
    const g = ctx.createRadialGradient(ox, oy, 3, ox, oy, len);
    g.addColorStop(0, color);
    g.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.moveTo(ox, oy);
    ctx.lineTo(ox + Math.cos(ang - half) * len, oy + Math.sin(ang - half) * len);
    ctx.lineTo(ox + Math.cos(ang + half) * len, oy + Math.sin(ang + half) * len);
    ctx.closePath();
    ctx.fill();
  }

  // ---------------- AVIATION ----------------
  // Clean flat A320 silhouette (36m x 11.5m). When ditched=true, y=0 is the waterline and a clear horizontal wing deck is drawn.
  function drawAirliner(ctx, w, h, t, ditched, opts) {
    // Local origin: if ditched, y=0 is waterline (fuselage bottom slightly submerged at +0.02h, roof at -0.37h, tail at -h).
    // If flying, y=0 is fuselage centerline, shifted so visual center matches.
    const yOff = ditched ? 0 : h * 0.34;
    const fuseH = h * 0.35;          // ~4.0m fuselage diameter
    const fuseTop = yOff - h * 0.37; // roof line
    const fuseBot = fuseTop + fuseH;
    const xL = -w * 0.5, xR = w * 0.5;

    // 1. Vertical tail stabilizer (11.5m height)
    poly(ctx, [
      [xL + w * 0.04, fuseTop + fuseH * 0.25],
      [xL + w * 0.01, yOff - h],
      [xL + w * 0.11, yOff - h],
      [xL + w * 0.22, fuseTop + fuseH * 0.08],
    ], "#1D3550");
    // subtle lighter leading-edge shade plane on tail
    poly(ctx, [
      [xL + w * 0.09, yOff - h],
      [xL + w * 0.11, yOff - h],
      [xL + w * 0.22, fuseTop + fuseH * 0.08],
      [xL + w * 0.19, fuseTop + fuseH * 0.08],
    ], "#2D4C6E");
    // muted crimson tail stripe
    poly(ctx, [
      [xL + w * 0.032, yOff - h * 0.72],
      [xL + w * 0.145, yOff - h * 0.72],
      [xL + w * 0.165, yOff - h * 0.62],
      [xL + w * 0.036, yOff - h * 0.62],
    ], "#B83B44");

    // 2. Main fuselage tube (clean off-white top, cool slate-gray belly shade plane)
    ctx.fillStyle = "#D4DEE8";
    ctx.beginPath();
    ctx.moveTo(xL + w * 0.02, fuseTop + fuseH * 0.42);
    ctx.quadraticCurveTo(xL + w * 0.12, fuseTop, xL + w * 0.22, fuseTop);
    ctx.lineTo(xR - w * 0.12, fuseTop);
    ctx.quadraticCurveTo(xR - w * 0.01, fuseTop + fuseH * 0.08, xR, fuseTop + fuseH * 0.58);
    ctx.quadraticCurveTo(xR - w * 0.02, fuseBot, xR - w * 0.10, fuseBot);
    ctx.lineTo(xL + w * 0.16, fuseBot);
    ctx.quadraticCurveTo(xL + w * 0.05, fuseBot - fuseH * 0.08, xL + w * 0.02, fuseTop + fuseH * 0.42);
    ctx.closePath();
    ctx.fill();

    // Belly flat shade plane (lower 38% of fuselage)
    ctx.save();
    ctx.clip();
    ctx.fillStyle = "#7D91A6";
    ctx.fillRect(xL, fuseTop + fuseH * 0.60, w, fuseH * 0.45);
    // Top lit highlight plane
    ctx.fillStyle = "rgba(255,255,255,0.22)";
    ctx.fillRect(xL, fuseTop, w, fuseH * 0.18);
    // Dark navy cheatline stripe
    ctx.fillStyle = "#20364D";
    ctx.fillRect(xL, fuseTop + fuseH * 0.54, w, fuseH * 0.08);
    ctx.restore();

    // 3. Cockpit windshield (clean dark glass polygon)
    poly(ctx, [
      [xR - w * 0.095, fuseTop + fuseH * 0.14],
      [xR - w * 0.036, fuseTop + fuseH * 0.22],
      [xR - w * 0.030, fuseTop + fuseH * 0.40],
      [xR - w * 0.095, fuseTop + fuseH * 0.38],
    ], "#1B2E42");
    // subtle glass glint
    poly(ctx, [
      [xR - w * 0.090, fuseTop + fuseH * 0.16],
      [xR - w * 0.060, fuseTop + fuseH * 0.20],
      [xR - w * 0.064, fuseTop + fuseH * 0.34],
      [xR - w * 0.090, fuseTop + fuseH * 0.34],
    ], "#5FA3C8");

    // 4. Crisp glowing cabin windows (minimalist rectangles, evenly spaced)
    ctx.fillStyle = ditched ? "rgba(246,216,140,0.72)" : "rgba(246,222,155,0.88)";
    const winY = fuseTop + fuseH * 0.28;
    const winW = w * 0.011, winH = fuseH * 0.15;
    for (let x = xL + w * 0.22; x < xR - w * 0.14; x += w * 0.026) {
      ctx.fillRect(x, winY, winW, winH);
    }

    // 5. Horizontal Wing Platform & Underwing Engine Nacelle
    if (ditched) {
      // Prominent flat horizontal wing deck extending low right at waterline (~1.0m = -0.092*h)
      // so passengers clearly stand ON the wing platform, never on the fuselage roof!
      const wy = yOff - h * 0.092;
      poly(ctx, [
        [-w * 0.26, wy + h * 0.045],
        [-w * 0.20, wy],
        [w * 0.21, wy],
        [w * 0.25, wy + h * 0.048],
      ], "#B8C7D6");
      // lit top surface edge of wing platform
      ctx.fillStyle = "#E4EDF5";
      ctx.fillRect(-w * 0.20, wy, w * 0.41, Math.max(2, h * 0.016));
      // darker under-wing shadow
      ctx.fillStyle = "#5B6F84";
      ctx.fillRect(-w * 0.25, wy + h * 0.036, w * 0.49, Math.max(2, h * 0.018));
      // animated white waterline foam along the floating hull
      const foamA = 0.45 + 0.18 * Math.sin(t * 3.1);
      ctx.fillStyle = `rgba(210,242,255,${foamA.toFixed(2)})`;
      for (let i = 0; i < 8; i++) {
        const fx = -w * 0.44 + i * w * 0.12 + Math.sin(t * 2.2 + i * 1.3) * 5;
        ctx.fillRect(fx, yOff - 1.5, w * 0.085, 3);
      }
    } else {
      // Swept mid-fuselage wing + jet engine nacelle
      poly(ctx, [
        [-w * 0.10, fuseTop + fuseH * 0.65],
        [w * 0.12, fuseTop + fuseH * 0.65],
        [-w * 0.04, fuseBot + fuseH * 0.22],
        [-w * 0.18, fuseBot + fuseH * 0.18],
      ], "#A5B7C9");
      rrect(ctx, w * 0.01, fuseBot - fuseH * 0.08, w * 0.13, fuseH * 0.44, fuseH * 0.18, "#4E6175");
      rrect(ctx, w * 0.02, fuseBot - fuseH * 0.08, w * 0.11, fuseH * 0.15, fuseH * 0.08, "#8FA4B8");
    }
  }

  function drawPlaneWreck(ctx, w, h) {
    // Broken fuselage hull resting at a slight angle on ground/snow
    ctx.save();
    ctx.rotate(-0.08);
    poly(ctx, [
      [-w * 0.48, -h * 0.1], [-w * 0.40, -h * 0.72], [w * 0.34, -h * 0.72],
      [w * 0.46, -h * 0.42], [w * 0.38, -h * 0.04], [-w * 0.48, -h * 0.02],
    ], "#C5D0DB");
    poly(ctx, [[-w * 0.48, -h * 0.28], [w * 0.42, -h * 0.28], [w * 0.38, -h * 0.02], [-w * 0.48, -h * 0.02]], "#6B7C8E");
    poly(ctx, [[-w * 0.48, -h * 0.1], [-w * 0.40, -h * 0.72], [-w * 0.34, -h * 0.45], [-w * 0.42, -h * 0.24]], "#232E3B");
    ctx.fillStyle = "#1E2B38";
    for (let x = -w * 0.28; x < w * 0.22; x += w * 0.08) ctx.fillRect(x, -h * 0.56, w * 0.04, h * 0.14);
    ctx.restore();
  }

  function drawHelicopter(ctx, w, h, t, withHoist, opts) {
    const bodyH = withHoist ? h * 0.48 : h;
    const cy = withHoist ? -h * 0.26 : 0;
    // Tail boom
    poly(ctx, [
      [-w * 0.47, cy - bodyH * 0.14], [-w * 0.04, cy - bodyH * 0.18],
      [-w * 0.04, cy + bodyH * 0.08], [-w * 0.45, cy - bodyH * 0.02],
    ], "#2D3D4E");
    // Tail fin + spinning tail rotor
    poly(ctx, [
      [-w * 0.49, cy - bodyH * 0.42], [-w * 0.42, cy - bodyH * 0.42],
      [-w * 0.39, cy + bodyH * 0.02], [-w * 0.47, cy + bodyH * 0.02],
    ], "#E05A2B");
    const tr = bodyH * 0.18 * (0.55 + 0.45 * Math.abs(Math.cos(t * 38)));
    ctx.fillStyle = "rgba(215,232,248,0.45)";
    ctx.fillRect(-w * 0.47 - tr, cy - bodyH * 0.28 - 1.5, tr * 2, 3);
    // Main fuselage pod
    rrect(ctx, -w * 0.12, cy - bodyH * 0.34, w * 0.54, bodyH * 0.62, bodyH * 0.26, "#364A5E");
    // Belly shade plane
    rrect(ctx, -w * 0.10, cy + bodyH * 0.06, w * 0.50, bodyH * 0.22, bodyH * 0.10, "#21303E");
    // High-vis rescue stripe
    ctx.fillStyle = "#E86A2C";
    ctx.fillRect(-w * 0.08, cy + bodyH * 0.02, w * 0.46, bodyH * 0.09);
    // Cockpit glass
    poly(ctx, [
      [w * 0.18, cy - bodyH * 0.26], [w * 0.37, cy - bodyH * 0.20],
      [w * 0.41, cy + bodyH * 0.04], [w * 0.18, cy + bodyH * 0.04],
    ], "#70BBE0");
    // Landing skids
    ctx.fillStyle = "#1B2530";
    ctx.fillRect(-w * 0.05, cy + bodyH * 0.40, w * 0.42, Math.max(2, bodyH * 0.07));
    ctx.fillRect(w * 0.05, cy + bodyH * 0.26, Math.max(2, w * 0.025), bodyH * 0.16);
    ctx.fillRect(w * 0.26, cy + bodyH * 0.26, Math.max(2, w * 0.025), bodyH * 0.16);
    // Rotor mast + animated translucent spinning rotor disc bar
    ctx.fillStyle = "#1E2A36";
    ctx.fillRect(w * 0.08, cy - bodyH * 0.52, Math.max(3, w * 0.04), bodyH * 0.20);
    const span = w * 0.48 * (0.78 + 0.22 * Math.sin(t * 46));
    ctx.fillStyle = "rgba(225,240,255,0.52)";
    ctx.fillRect(w * 0.10 - span, cy - bodyH * 0.54, span * 2, Math.max(2.5, bodyH * 0.07));
    // Navigation beacon
    const blink = Math.sin(t * 9) > 0.2 ? 0.9 : 0.25;
    glowDot(ctx, -w * 0.46, cy - bodyH * 0.40, bodyH * 0.35, `rgba(255,70,70,${blink})`);
    if (withHoist) {
      ctx.strokeStyle = "rgba(220,234,248,0.8)";
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(w * 0.16, cy + bodyH * 0.28); ctx.lineTo(w * 0.16, h * 0.42); ctx.stroke();
      rrect(ctx, w * 0.04, h * 0.38, w * 0.24, h * 0.10, 4, "#F29E38");
    }
  }

  function drawBirdFlock(ctx, w, h, t) {
    const birds = [
      [-0.38, -0.22, 0.9, 0.0], [-0.14, -0.34, 1.0, 1.1], [0.06, -0.10, 1.05, 2.2],
      [0.26, -0.28, 0.85, 3.1], [0.40, 0.05, 0.9, 4.0], [-0.20, 0.16, 0.8, 5.1], [0.10, 0.26, 0.85, 0.6],
    ];
    ctx.strokeStyle = "#1D2A38";
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (const [fx, fy, sc, ph] of birds) {
      const bx = fx * w, by = fy * h + Math.sin(t * 4.5 + ph) * h * 0.04;
      const bw = w * 0.11 * sc;
      const flap = Math.sin(t * 14 + ph) * h * 0.11 * sc;
      ctx.lineWidth = Math.max(2, h * 0.045 * sc);
      ctx.beginPath();
      ctx.moveTo(bx - bw, by - flap);
      ctx.quadraticCurveTo(bx - bw * 0.35, by - Math.abs(flap) * 0.5 - 2, bx, by);
      ctx.quadraticCurveTo(bx + bw * 0.35, by - Math.abs(flap) * 0.5 - 2, bx + bw, by - flap);
      ctx.stroke();
    }
  }

  // ---------------- MARITIME ----------------
  function drawCommuterFerry(ctx, w, h, t) {
    // y = 0 is waterline. Charcoal hull, off-white lower boarding deck at y = -0.245h (1.6m), cabin + pilothouse aft.
    const deckY = -h * 0.245;
    // Hull (deep charcoal with lighter top trim)
    poly(ctx, [
      [-w * 0.48, h * 0.06], [-w * 0.50, deckY], [w * 0.50, deckY],
      [w * 0.44, h * 0.06],
    ], "#222D3A");
    ctx.fillStyle = "#E85D2A"; // clean waterline rescue stripe
    ctx.fillRect(-w * 0.48, -h * 0.11, w * 0.94, Math.max(2.5, h * 0.055));
    // Crisp off-white lower boarding deck floor & low bow railing (open boarding zone on right half: x = +0.04w..+0.46w)
    ctx.fillStyle = "#DCE5EE";
    ctx.fillRect(-w * 0.50, deckY - h * 0.04, w * 1.0, Math.max(3, h * 0.05));
    // Open bow safety rail
    ctx.strokeStyle = "rgba(220,232,244,0.65)";
    ctx.lineWidth = Math.max(1.5, h * 0.02);
    ctx.beginPath();
    ctx.moveTo(w * 0.05, deckY - h * 0.13); ctx.lineTo(w * 0.46, deckY - h * 0.13);
    for (let rx = w * 0.08; rx <= w * 0.46; rx += w * 0.095) {
      ctx.moveTo(rx, deckY - h * 0.13); ctx.lineTo(rx, deckY - h * 0.02);
    }
    ctx.stroke();
    // Main passenger cabin (aft/mid: x = -0.44w .. +0.06w)
    rrect(ctx, -w * 0.44, -h * 0.68, w * 0.50, h * 0.43, 4, "#DCE4EC");
    // Cabin lower shadow strip
    ctx.fillStyle = "#A9B8C7";
    ctx.fillRect(-w * 0.44, -h * 0.34, w * 0.50, h * 0.09);
    // Upper pilothouse / bridge
    rrect(ctx, -w * 0.24, -h * 0.96, w * 0.26, h * 0.29, 4, "#C5D2DF");
    // Warm glowing cabin windows
    ctx.fillStyle = "#F6D88C";
    for (let x = -w * 0.40; x < w * 0.01; x += w * 0.082) {
      ctx.fillRect(x, -h * 0.58, w * 0.056, h * 0.18);
    }
    // Bridge glass
    ctx.fillStyle = "#6FC2E4";
    ctx.fillRect(-w * 0.18, -h * 0.89, w * 0.18, h * 0.14);
    // Mast & amber beacon
    ctx.fillStyle = "#485A6E";
    ctx.fillRect(-w * 0.14, -h * 1.06, Math.max(2, w * 0.012), h * 0.12);
    glowDot(ctx, -w * 0.14, -h * 1.06, h * 0.28, "rgba(255,196,80,0.85)");
    // Waterline bow foam
    ctx.fillStyle = "rgba(210,242,255,0.55)";
    ctx.fillRect(w * 0.22, -2, w * 0.28, 3.5);
  }

  function drawCoastGuardBoat(ctx, w, h, t) {
    const deckY = -h * 0.26;
    poly(ctx, [[-w * 0.48, h * 0.06], [-w * 0.50, deckY], [w * 0.50, deckY - h * 0.05], [w * 0.40, h * 0.06]], "#DCE5EE");
    poly(ctx, [[-w * 0.48, h * 0.06], [-w * 0.49, -h * 0.08], [w * 0.45, -h * 0.08], [w * 0.40, h * 0.06]], "#9AAAB8");
    // Bold Coast Guard diagonal orange stripe
    poly(ctx, [[w * 0.12, deckY], [w * 0.24, deckY], [w * 0.16, h * 0.04], [w * 0.04, h * 0.04]], "#E85A24");
    // Cabin
    rrect(ctx, -w * 0.36, -h * 0.78, w * 0.42, h * 0.52, 4, "#C7D4E0");
    ctx.fillStyle = "#67B9DE";
    ctx.fillRect(-w * 0.18, -h * 0.70, w * 0.20, h * 0.20);
    // Flashing blue/red strobe on cabin roof
    const on = Math.sin(t * 14) > 0;
    glowDot(ctx, -w * 0.15, -h * 0.84, h * 0.42, on ? "rgba(240,56,66,0.88)" : "rgba(40,160,255,0.88)");
  }

  function drawCargoShip(ctx, w, h) {
    const deckY = -h * 0.35;
    poly(ctx, [[-w * 0.48, h * 0.05], [-w * 0.50, deckY], [w * 0.50, deckY - h * 0.06], [w * 0.44, h * 0.05]], "#1C2632");
    ctx.fillStyle = "#9C3434";
    ctx.fillRect(-w * 0.48, -h * 0.10, w * 0.93, h * 0.12);
    // Flat container stacks
    const colors = ["#3B6B8C", "#A65D4B", "#5B7A5E", "#B88A44", "#4C7B7A"];
    for (let c = 0; c < 6; c++) {
      for (let r = 0; r < 2; r++) {
        ctx.fillStyle = colors[(c + r * 2) % colors.length];
        ctx.fillRect(-w * 0.26 + c * w * 0.105, deckY - (r + 1) * h * 0.14, w * 0.095, h * 0.125);
      }
    }
    // Aft bridge tower
    rrect(ctx, -w * 0.44, -h * 0.92, w * 0.15, h * 0.57, 3, "#CFD9E3");
    ctx.fillStyle = "#F6D88C";
    ctx.fillRect(-w * 0.41, -h * 0.84, w * 0.10, h * 0.09);
  }

  function drawRescueBoat(ctx, w, h) {
    // Orange inflatable RHIB with dark floor & outboard
    rrect(ctx, -w * 0.48, -h * 0.55, w * 0.96, h * 0.58, h * 0.28, "#E86A24");
    rrect(ctx, -w * 0.44, -h * 0.22, w * 0.88, h * 0.24, h * 0.12, "#B24614");
    ctx.fillStyle = "#2A3644";
    ctx.fillRect(-w * 0.32, -h * 0.52, w * 0.62, h * 0.18);
    rrect(ctx, -w * 0.50, -h * 0.72, w * 0.14, h * 0.42, 3, "#25313E");
  }

  function drawLifeRaft(ctx, w, h, t) {
    // Bright hi-vis orange flat inflatable raft with visible dark interior seating rim + gentle wave bob
    const bob = Math.sin(t * 2.6) * 2;
    ctx.save();
    ctx.translate(0, bob);
    // Lower submerged pontoon shadow
    rrect(ctx, -w * 0.48, -h * 0.24, w * 0.96, h * 0.30, h * 0.14, "#B84912");
    // Upper hi-vis orange inflatable ring
    rrect(ctx, -w * 0.50, -h * 0.68, w * 1.00, h * 0.50, h * 0.24, "#F57420");
    // Lit top highlight along rim
    rrect(ctx, -w * 0.42, -h * 0.66, w * 0.84, h * 0.14, h * 0.07, "#FFA052");
    // Visible dark interior seating well (passengers sit inside this rim!)
    rrect(ctx, -w * 0.36, -h * 0.54, w * 0.72, h * 0.24, h * 0.10, "#232E3B");
    // Grab-line loops on side
    ctx.strokeStyle = "rgba(255,244,205,0.6)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(-w * 0.38, -h * 0.36); ctx.quadraticCurveTo(-w * 0.18, -h * 0.20, 0, -h * 0.36);
    ctx.quadraticCurveTo(w * 0.18, -h * 0.20, w * 0.38, -h * 0.36);
    ctx.stroke();
    ctx.restore();
  }

  function drawWoodenCanoe(ctx, w, h) {
    poly(ctx, [[-w * 0.50, -h * 0.55], [-w * 0.34, h * 0.04], [w * 0.34, h * 0.04], [w * 0.50, -h * 0.55]], "#8C5D38");
    poly(ctx, [[-w * 0.44, -h * 0.24], [-w * 0.34, h * 0.04], [w * 0.34, h * 0.04], [w * 0.44, -h * 0.24]], "#633F24");
  }

  // ---------------- ROAD & HEAVY RESCUE ----------------
  function drawAmbulance(ctx, w, h, t) {
    const wh = h * 0.22;
    // Box body (muted off-white) + cab
    rrect(ctx, -w * 0.48, -h * 0.94, w * 0.64, h * 0.72, 4, "#DCE4EC");
    rrect(ctx, w * 0.14, -h * 0.82, w * 0.34, h * 0.60, 5, "#CFD9E3");
    // Lower shade strip
    ctx.fillStyle = "#9BAAB8";
    ctx.fillRect(-w * 0.48, -h * 0.34, w * 0.96, h * 0.12);
    // Crimson medical stripe & flat cross
    ctx.fillStyle = "#D63B46";
    ctx.fillRect(-w * 0.48, -h * 0.52, w * 0.94, h * 0.11);
    ctx.fillRect(-w * 0.22, -h * 0.82, w * 0.05, h * 0.22);
    ctx.fillRect(-w * 0.27, -h * 0.74, w * 0.15, h * 0.06);
    // Cab glass
    poly(ctx, [[w * 0.22, -h * 0.76], [w * 0.41, -h * 0.74], [w * 0.44, -h * 0.54], [w * 0.22, -h * 0.54]], "#5FA8CE");
    // Wheels
    wheel(ctx, -w * 0.28, -wh, wh);
    wheel(ctx, w * 0.30, -wh, wh);
    // Animated red/blue siren wash
    const on = Math.sin(t * 14) > 0;
    ctx.fillStyle = on ? "#FF3B47" : "#2D9CFF";
    ctx.fillRect(w * 0.16, -h * 0.99, w * 0.12, h * 0.08);
    glowDot(ctx, w * 0.22, -h * 0.96, h * 0.95, on ? "rgba(255,55,70,0.72)" : "rgba(40,155,255,0.72)");
  }

  function drawFireTruck(ctx, w, h, t) {
    const wh = h * 0.21;
    rrect(ctx, -w * 0.48, -h * 0.86, w * 0.96, h * 0.64, 4, "#C7323B");
    ctx.fillStyle = "#8F2229";
    ctx.fillRect(-w * 0.48, -h * 0.34, w * 0.96, h * 0.12);
    ctx.fillStyle = "#E8D44A";
    ctx.fillRect(-w * 0.48, -h * 0.48, w * 0.96, h * 0.07);
    // Pale gray ladder bar on roof
    ctx.fillStyle = "#CBD5DF";
    ctx.fillRect(-w * 0.44, -h * 0.98, w * 0.72, h * 0.09);
    // Cab window
    ctx.fillStyle = "#6BB2D6";
    ctx.fillRect(w * 0.28, -h * 0.78, w * 0.16, h * 0.24);
    wheel(ctx, -w * 0.30, -wh, wh);
    wheel(ctx, w * 0.32, -wh, wh);
    const on = Math.sin(t * 13) > 0;
    glowDot(ctx, w * 0.34, -h * 0.94, h * 0.85, on ? "rgba(255,55,70,0.75)" : "rgba(255,180,45,0.75)");
  }

  function drawSedan(ctx, w, h) {
    const wh = h * 0.26;
    rrect(ctx, -w * 0.48, -h * 0.58, w * 0.96, h * 0.38, 6, "#4A5A6B");
    poly(ctx, [[-w * 0.28, -h * 0.56], [-w * 0.16, -h * 0.94], [w * 0.16, -h * 0.94], [w * 0.30, -h * 0.56]], "#3B4A59");
    poly(ctx, [[-w * 0.14, -h * 0.88], [w * 0.14, -h * 0.88], [w * 0.24, -h * 0.60], [-w * 0.22, -h * 0.60]], "#70A8C8");
    wheel(ctx, -w * 0.28, -wh, wh);
    wheel(ctx, w * 0.28, -wh, wh);
  }

  function drawWinchTruck(ctx, w, h, t) {
    const wh = h * 0.20;
    rrect(ctx, -w * 0.48, -h * 0.48, w * 0.66, h * 0.28, 3, "#D9A22B");
    rrect(ctx, w * 0.16, -h * 0.78, w * 0.32, h * 0.58, 4, "#E6B23A");
    ctx.fillStyle = "#67A9CC";
    ctx.fillRect(w * 0.28, -h * 0.72, w * 0.16, h * 0.22);
    // Angled crane boom
    ctx.strokeStyle = "#B8841E"; ctx.lineWidth = Math.max(4, h * 0.12); ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(-w * 0.14, -h * 0.46); ctx.lineTo(-w * 0.44, -h * 0.98); ctx.stroke();
    wheel(ctx, -w * 0.30, -wh, wh);
    wheel(ctx, w * 0.32, -wh, wh);
    glowDot(ctx, w * 0.24, -h * 0.84, h * 0.5, Math.sin(t * 11) > 0 ? "rgba(255,180,40,0.7)" : "rgba(255,180,40,0.2)");
  }

  function drawExcavator(ctx, w, h, t) {
    // Tracks
    rrect(ctx, -w * 0.44, -h * 0.26, w * 0.62, h * 0.26, h * 0.13, "#26313E");
    // Cab
    rrect(ctx, -w * 0.40, -h * 0.74, w * 0.46, h * 0.48, 5, "#E0A82E");
    ctx.fillStyle = "#6BB2D6";
    ctx.fillRect(-w * 0.14, -h * 0.68, w * 0.16, h * 0.24);
    // Articulated boom + bucket
    const nod = Math.sin(t * 2.2) * h * 0.04;
    ctx.strokeStyle = "#C48D1E"; ctx.lineWidth = Math.max(4, h * 0.11); ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(w * 0.02, -h * 0.52);
    ctx.lineTo(w * 0.26, -h * 0.92 + nod);
    ctx.lineTo(w * 0.42, -h * 0.34 + nod);
    ctx.stroke();
    poly(ctx, [[w * 0.38, -h * 0.34 + nod], [w * 0.50, -h * 0.22 + nod], [w * 0.34, -h * 0.10 + nod]], "#4A5866");
  }

  function drawAugerDrill(ctx, w, h, t) {
    // Tracked horizontal boring rig + spinning spiral tip
    rrect(ctx, -w * 0.48, -h * 0.28, w * 0.56, h * 0.28, h * 0.12, "#242F3B");
    rrect(ctx, -w * 0.46, -h * 0.86, w * 0.52, h * 0.58, 5, "#D99C26");
    ctx.fillStyle = "#9C6E18";
    ctx.fillRect(-w * 0.46, -h * 0.42, w * 0.52, h * 0.14);
    // Horizontal steel casing & spinning auger spiral
    ctx.fillStyle = "#7D8E9E";
    ctx.fillRect(w * 0.04, -h * 0.62, w * 0.42, h * 0.24);
    ctx.strokeStyle = "#DCE5EE"; ctx.lineWidth = Math.max(2, h * 0.06);
    const shift = (t * 48) % (w * 0.08);
    for (let x = w * 0.08 + shift; x < w * 0.44; x += w * 0.08) {
      ctx.beginPath(); ctx.moveTo(x, -h * 0.62); ctx.lineTo(x + w * 0.04, -h * 0.38); ctx.stroke();
    }
    poly(ctx, [[w * 0.44, -h * 0.64], [w * 0.52, -h * 0.50], [w * 0.44, -h * 0.36]], "#B6C4D2");
  }

  function drawDrillRigVertical(ctx, w, h, t) {
    // Tall flat lattice mast + spinning drill pipe
    rrect(ctx, -w * 0.46, -h * 0.14, w * 0.92, h * 0.14, 3, "#364454");
    ctx.strokeStyle = "#D49B2A"; ctx.lineWidth = Math.max(2.5, w * 0.06);
    ctx.beginPath();
    ctx.moveTo(-w * 0.32, -h * 0.14); ctx.lineTo(-w * 0.14, -h);
    ctx.moveTo(w * 0.32, -h * 0.14); ctx.lineTo(w * 0.14, -h);
    ctx.moveTo(-w * 0.16, -h); ctx.lineTo(w * 0.16, -h);
    ctx.stroke();
    ctx.lineWidth = Math.max(1.5, w * 0.03);
    for (let k = 0; k < 6; k++) {
      const y0 = -h * (0.16 + k * 0.135), y1 = -h * (0.295 + k * 0.135);
      const x0 = w * (0.30 - k * 0.028), x1 = w * (0.27 - k * 0.028);
      ctx.beginPath(); ctx.moveTo(-x0, y0); ctx.lineTo(x1, y1); ctx.moveTo(x0, y0); ctx.lineTo(-x1, y1); ctx.stroke();
    }
    // Spinning center drill string
    ctx.fillStyle = "#A2B2C2";
    ctx.fillRect(-Math.max(2, w * 0.04), -h * 0.96, Math.max(4, w * 0.08), h * 0.96);
    ctx.fillStyle = "#F5A623";
    const py = -h * 0.72 + Math.sin(t * 2.5) * h * 0.06;
    ctx.fillRect(-w * 0.14, py, w * 0.28, h * 0.05);
  }

  function drawRescueCapsule(ctx, w, h) {
    rrect(ctx, -w * 0.42, -h * 0.95, w * 0.84, h * 0.95, w * 0.38, "#F2BE30");
    rrect(ctx, -w * 0.36, -h * 0.85, w * 0.20, h * 0.75, w * 0.08, "#FCE08B");
    rrect(ctx, -w * 0.18, -h * 0.76, w * 0.36, h * 0.42, 4, "#1E2B38");
  }

  function drawRescueTripod(ctx, w, h) {
    ctx.strokeStyle = "#CBD5DF"; ctx.lineWidth = Math.max(2.5, w * 0.05); ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(-w * 0.44, 0); ctx.lineTo(0, -h * 0.96);
    ctx.moveTo(w * 0.44, 0); ctx.lineTo(0, -h * 0.96);
    ctx.moveTo(0, -h * 0.08); ctx.lineTo(0, -h * 0.96);
    ctx.stroke();
    rrect(ctx, -w * 0.12, -h, w * 0.24, h * 0.12, 3, "#E89A24");
  }

  function drawWaterPump(ctx, w, h, t) {
    rrect(ctx, -w * 0.44, -h * 0.18, w * 0.88, h * 0.18, 3, "#2A3644");
    rrect(ctx, -w * 0.38, -h * 0.86, w * 0.76, h * 0.68, 5, "#E0A82E");
    rrect(ctx, -w * 0.32, -h * 0.78, w * 0.36, h * 0.46, 3, "#364656");
    // Animated pressurized discharge water arc
    const ox = w * 0.40, oy = -h * 0.56;
    for (let k = 0; k < 18; k++) {
      const u = ((t * 1.6 + k / 18) % 1 + 1) % 1;
      const dx = ox + u * w * 1.45;
      const dy = oy - Math.sin(u * Math.PI * 0.85) * h * 0.55 + u * u * h * 0.95;
      ctx.fillStyle = `rgba(170,226,255,${(0.75 * (1 - u)).toFixed(2)})`;
      ctx.beginPath(); ctx.arc(dx, dy, 2.2 + 2.2 * u, 0, Math.PI * 2); ctx.fill();
    }
  }

  function drawSteelPipe(ctx, w, h) {
    rrect(ctx, -w * 0.48, -h * 0.92, w * 0.96, h * 0.88, 4, "#6A7B8C");
    ctx.fillStyle = "#9BAAB8";
    ctx.fillRect(-w * 0.48, -h * 0.86, w * 0.96, h * 0.22);
    ctx.fillStyle = "#465564";
    ctx.fillRect(-w * 0.48, -h * 0.28, w * 0.96, h * 0.22);
    // Flanges
    ctx.fillStyle = "#8899AA";
    ctx.fillRect(-w * 0.50, -h, w * 0.06, h);
    ctx.fillRect(w * 0.44, -h, w * 0.06, h);
  }

  function drawMineCart(ctx, w, h) {
    poly(ctx, [[-w * 0.46, -h * 0.92], [w * 0.46, -h * 0.92], [w * 0.36, -h * 0.28], [-w * 0.36, -h * 0.28]], "#566473");
    poly(ctx, [[-w * 0.38, -h * 0.92], [-w * 0.14, -h * 1.12], [w * 0.18, -h * 1.08], [w * 0.38, -h * 0.92]], "#3E4A56");
    wheel(ctx, -w * 0.24, -h * 0.16, h * 0.16);
    wheel(ctx, w * 0.24, -h * 0.16, h * 0.16);
  }

  // ---------------- BASE & MEDICAL ----------------
  function drawCommandTent(ctx, w, h) {
    // Support poles
    ctx.fillStyle = "#8C9CAA";
    ctx.fillRect(-w * 0.44, -h * 0.72, Math.max(2, w * 0.03), h * 0.72);
    ctx.fillRect(w * 0.41, -h * 0.72, Math.max(2, w * 0.03), h * 0.72);
    // Warm interior ambient glow
    ctx.fillStyle = "rgba(255,212,135,0.14)";
    ctx.fillRect(-w * 0.42, -h * 0.68, w * 0.84, h * 0.68);
    // Orange pitched canopy
    poly(ctx, [[-w * 0.50, -h * 0.68], [0, -h], [w * 0.50, -h * 0.68]], "#E06D28");
    poly(ctx, [[0, -h], [w * 0.50, -h * 0.68], [0, -h * 0.68]], "#BA541A");
  }

  function drawBasecampTent(ctx, w, h) {
    poly(ctx, [[-w * 0.50, 0], [-w * 0.18, -h], [w * 0.18, -h], [w * 0.50, 0]], "#DF6D26");
    poly(ctx, [[-w * 0.18, -h], [w * 0.18, -h], [w * 0.50, 0], [0, 0]], "#B55118");
    poly(ctx, [[-w * 0.14, 0], [0, -h * 0.58], [w * 0.14, 0]], "#F2CC7E");
  }

  function drawFloodlightTower(ctx, w, h) {
    rrect(ctx, -w * 0.44, -h * 0.22, w * 0.88, h * 0.22, 3, "#D9A22B");
    ctx.fillStyle = "#9AAAB8";
    ctx.fillRect(-Math.max(2, w * 0.05), -h * 0.94, Math.max(4, w * 0.10), h * 0.74);
    rrect(ctx, -w * 0.34, -h, w * 0.68, h * 0.10, 3, "#4A5A6A");
    ctx.fillStyle = "#FFF5D6";
    ctx.fillRect(-w * 0.28, -h * 0.98, w * 0.22, h * 0.06);
    ctx.fillRect(w * 0.06, -h * 0.98, w * 0.22, h * 0.06);
    glowDot(ctx, 0, -h * 0.94, w * 0.85, "rgba(255,244,200,0.85)");
  }

  function drawGurney(ctx, w, h) {
    ctx.strokeStyle = "#8C9CAA"; ctx.lineWidth = Math.max(2, h * 0.06);
    ctx.beginPath();
    ctx.moveTo(-w * 0.34, -h * 0.14); ctx.lineTo(w * 0.34, -h * 0.62);
    ctx.moveTo(w * 0.34, -h * 0.14); ctx.lineTo(-w * 0.34, -h * 0.62);
    ctx.stroke();
    rrect(ctx, -w * 0.48, -h * 0.76, w * 0.96, h * 0.16, 4, "#DCE4EC");
    rrect(ctx, -w * 0.44, -h * 0.88, w * 0.86, h * 0.14, 4, "#D65A38");
    wheel(ctx, -w * 0.34, -h * 0.10, h * 0.10);
    wheel(ctx, w * 0.34, -h * 0.10, h * 0.10);
  }

  function drawStretcherBoard(ctx, w, h) {
    rrect(ctx, -w * 0.48, -h * 0.44, w * 0.96, h * 0.32, 4, "#E6842E");
    ctx.fillStyle = "#2A3644";
    ctx.fillRect(-w * 0.32, -h * 0.44, w * 0.08, h * 0.32);
    ctx.fillRect(w * 0.24, -h * 0.44, w * 0.08, h * 0.32);
  }

  function drawOxygenRack(ctx, w, h) {
    rrect(ctx, -w * 0.48, -h * 0.88, w * 0.96, h * 0.88, 3, "#344250");
    for (let i = 0; i < 4; i++) {
      const cx = -w * 0.34 + i * w * 0.225;
      rrect(ctx, cx - w * 0.08, -h * 0.96, w * 0.16, h * 0.88, w * 0.08, "#4D8A6B");
      ctx.fillStyle = "#B8C6D4";
      ctx.fillRect(cx - w * 0.03, -h, w * 0.06, h * 0.06);
    }
  }

  function drawGenerator(ctx, w, h) {
    rrect(ctx, -w * 0.46, -h * 0.90, w * 0.92, h * 0.78, 4, "#D9A22B");
    rrect(ctx, -w * 0.38, -h * 0.78, w * 0.48, h * 0.52, 3, "#2A3644");
    rrect(ctx, -w * 0.48, -h * 0.14, w * 0.96, h * 0.14, 2, "#1E2732");
  }

  function drawRescueDog(ctx, w, h) {
    // Clean flat silhouette of SAR dog in orange vest
    rrect(ctx, -w * 0.32, -h * 0.62, w * 0.54, h * 0.26, 5, "#8A6240");
    rrect(ctx, -w * 0.14, -h * 0.64, w * 0.28, h * 0.28, 3, "#E86A24");
    ctx.fillStyle = "#725034";
    ctx.fillRect(-w * 0.28, -h * 0.38, w * 0.09, h * 0.38);
    ctx.fillRect(w * 0.10, -h * 0.38, w * 0.09, h * 0.38);
    poly(ctx, [[w * 0.16, -h * 0.58], [w * 0.30, -h * 0.92], [w * 0.46, -h * 0.78], [w * 0.32, -h * 0.54]], "#8A6240");
  }

  // ---------------- HAZARDS & TERRAIN ----------------
  function drawRockBoulder(ctx, w, h) {
    poly(ctx, [[-w * 0.48, 0], [-w * 0.42, -h * 0.62], [-w * 0.12, -h], [w * 0.26, -h * 0.86], [w * 0.48, -h * 0.34], [w * 0.44, 0]], "#3E4A57");
    poly(ctx, [[-w * 0.12, -h], [w * 0.26, -h * 0.86], [w * 0.48, -h * 0.34], [w * 0.08, -h * 0.42]], "#546373");
  }

  function drawRubblePile(ctx, w, h) {
    poly(ctx, [[-w * 0.50, 0], [-w * 0.32, -h * 0.62], [0, -h], [w * 0.30, -h * 0.68], [w * 0.50, 0]], "#333D48");
    poly(ctx, [[-w * 0.26, 0], [-w * 0.08, -h * 0.72], [w * 0.22, -h * 0.44], [w * 0.34, 0]], "#475361");
    poly(ctx, [[-w * 0.40, 0], [-w * 0.24, -h * 0.38], [-w * 0.04, 0]], "#262E38");
  }

  function drawCollapsedSlab(ctx, w, h) {
    poly(ctx, [[-w * 0.50, 0], [-w * 0.42, -h * 0.88], [w * 0.44, -h * 0.48], [w * 0.50, 0]], "#3C4652");
    poly(ctx, [[-w * 0.42, -h * 0.88], [w * 0.44, -h * 0.48], [w * 0.40, -h * 0.34], [-w * 0.44, -h * 0.72]], "#586575");
  }

  function drawAvalanche(ctx, w, h) {
    poly(ctx, [[-w * 0.50, 0], [-w * 0.28, -h * 0.76], [w * 0.06, -h], [w * 0.36, -h * 0.58], [w * 0.50, 0]], "#C8D9E8");
    poly(ctx, [[w * 0.06, -h], [w * 0.36, -h * 0.58], [w * 0.50, 0], [0, 0]], "#9BB5CC");
  }

  function drawFlames(ctx, w, h, t) {
    // 3-tone flickering flat flames
    const f1 = Math.sin(t * 11) * h * 0.06;
    const f2 = Math.cos(t * 15) * h * 0.07;
    poly(ctx, [[-w * 0.46, 0], [-w * 0.30, -h * 0.72 + f1], [0, -h + f2], [w * 0.32, -h * 0.68 - f1], [w * 0.46, 0]], "#D9441E");
    poly(ctx, [[-w * 0.30, 0], [-w * 0.16, -h * 0.56 - f2], [w * 0.04, -h * 0.78 + f1], [w * 0.26, -h * 0.46], [w * 0.32, 0]], "#F58A22");
    poly(ctx, [[-w * 0.16, 0], [0, -h * 0.48 + f2], [w * 0.16, 0]], "#FCE068");
  }

  function drawShorePier(ctx, w, h) {
    // Grounded waterfront pier / dock pilings descending into the water
    ctx.fillStyle = "#1E2733";
    const cols = 6;
    for (let i = 0; i < cols; i++) {
      const px = -w * 0.46 + i * (w * 0.92 / (cols - 1));
      ctx.fillRect(px - w * 0.025, -h, w * 0.05, h * 1.45);
    }
    // Concrete/timber deck beam
    ctx.fillStyle = "#3E4A59";
    ctx.fillRect(-w * 0.50, -h, w, h * 0.26);
    ctx.fillStyle = "#5D6D80";
    ctx.fillRect(-w * 0.50, -h, w, Math.max(3, h * 0.08));
  }

  function drawSuburbanHouses(ctx, w, h) {
    for (let i = 0; i < 3; i++) {
      const hx = -w * 0.46 + i * w * 0.32, hw = w * 0.28;
      ctx.fillStyle = "#1B2634";
      ctx.fillRect(hx, -h * 0.62, hw, h * 0.62);
      poly(ctx, [[hx - 4, -h * 0.62], [hx + hw / 2, -h], [hx + hw + 4, -h * 0.62]], "#131C28");
      ctx.fillStyle = "rgba(246,216,140,0.65)";
      ctx.fillRect(hx + hw * 0.2, -h * 0.46, hw * 0.22, h * 0.20);
      ctx.fillRect(hx + hw * 0.58, -h * 0.46, hw * 0.22, h * 0.20);
    }
  }

  function drawCityBuilding(ctx, w, h) {
    ctx.fillStyle = "#172230";
    ctx.fillRect(-w * 0.5, -h, w, h);
    ctx.fillStyle = "#202E40";
    ctx.fillRect(-w * 0.5, -h, w * 0.16, h);
    ctx.fillStyle = "rgba(246,216,140,0.45)";
    for (let r = 0; r < 6; r++) for (let c = 0; c < 3; c++) {
      if ((r + c) % 2 === 0) ctx.fillRect(-w * 0.34 + c * w * 0.26, -h * 0.90 + r * h * 0.14, w * 0.16, h * 0.08);
    }
  }

  function drawMountainRidge(ctx, w, h) {
    poly(ctx, [[-w * 0.5, 0], [-w * 0.22, -h * 0.78], [0, -h], [w * 0.26, -h * 0.68], [w * 0.5, 0]], "#162436");
    poly(ctx, [[0, -h], [w * 0.26, -h * 0.68], [w * 0.5, 0], [w * 0.08, 0]], "#0F1A28");
  }

  function drawJungleCanopy(ctx, w, h) {
    const blobs = [[-0.32, -0.58, 0.24], [-0.08, -0.74, 0.28], [0.22, -0.66, 0.26], [0.36, -0.46, 0.20]];
    ctx.fillStyle = "#1A2E28";
    for (const [fx] of blobs) ctx.fillRect(fx * w - w * 0.03, -h * 0.55, w * 0.06, h * 0.55);
    for (const [fx, fy, r] of blobs) {
      ctx.fillStyle = "#1E3A30";
      ctx.beginPath(); ctx.arc(fx * w, fy * h, w * r, 0, Math.PI * 2); ctx.fill();
    }
  }

  function drawTreeFallen(ctx, w, h) {
    ctx.strokeStyle = "#3E3228"; ctx.lineWidth = Math.max(4, h * 0.24); ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(-w * 0.48, -h * 0.16); ctx.lineTo(w * 0.44, -h * 0.42); ctx.stroke();
  }

  function drawGenericBox(ctx, w, h, fill) {
    rrect(ctx, -w * 0.46, -h * 0.92, w * 0.92, h * 0.92, 4, fill || "#4A5A6B");
  }

  // Master draw entrypoint
  function draw(ctx, id, x, y, w, h, facing, t, opts) {
    const cid = resolveId(id);
    const o = opts || {};
    const alpha = o.alpha !== undefined ? o.alpha : 1;
    const pitch = Number(o.pitch || 0);
    const sinkY = Number(o.sinkY || 0);
    const f = facing < 0 ? -1 : 1;

    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.translate(x, y + sinkY);
    if (pitch) ctx.rotate(pitch * f);
    if (f < 0) ctx.scale(-1, 1);

    if (cid === "airliner_plane") drawAirliner(ctx, w, h, t, false, o);
    else if (cid === "airliner_ditched") drawAirliner(ctx, w, h, t, true, o);
    else if (cid === "plane_wreck") drawPlaneWreck(ctx, w, h);
    else if (cid === "helicopter") drawHelicopter(ctx, w, h, t, false, o);
    else if (cid === "helicopter_hoist") drawHelicopter(ctx, w, h, t, true, o);
    else if (cid === "bird_flock") drawBirdFlock(ctx, w, h, t);
    else if (cid === "commuter_ferry") drawCommuterFerry(ctx, w, h, t);
    else if (cid === "coast_guard_boat") drawCoastGuardBoat(ctx, w, h, t);
    else if (cid === "cargo_ship") drawCargoShip(ctx, w, h);
    else if (cid === "rescue_boat") drawRescueBoat(ctx, w, h);
    else if (cid === "life_raft") drawLifeRaft(ctx, w, h, t);
    else if (cid === "wooden_canoe") drawWoodenCanoe(ctx, w, h);
    else if (cid === "ambulance") drawAmbulance(ctx, w, h, t);
    else if (cid === "fire_truck") drawFireTruck(ctx, w, h, t);
    else if (cid === "sedan_car") drawSedan(ctx, w, h);
    else if (cid === "winch_truck") drawWinchTruck(ctx, w, h, t);
    else if (cid === "excavator") drawExcavator(ctx, w, h, t);
    else if (cid === "auger_drill") drawAugerDrill(ctx, w, h, t);
    else if (cid === "drill_rig_vertical") drawDrillRigVertical(ctx, w, h, t);
    else if (cid === "rescue_capsule") drawRescueCapsule(ctx, w, h);
    else if (cid === "rescue_tripod") drawRescueTripod(ctx, w, h);
    else if (cid === "water_pump_hose") drawWaterPump(ctx, w, h, t);
    else if (cid === "steel_pipe") drawSteelPipe(ctx, w, h);
    else if (cid === "mine_cart") drawMineCart(ctx, w, h);
    else if (cid === "command_tent") drawCommandTent(ctx, w, h);
    else if (cid === "basecamp_tent") drawBasecampTent(ctx, w, h);
    else if (cid === "floodlight_tower") drawFloodlightTower(ctx, w, h);
    else if (cid === "gurney_rolling") drawGurney(ctx, w, h);
    else if (cid === "stretcher_board") drawStretcherBoard(ctx, w, h);
    else if (cid === "oxygen_tank_rack") drawOxygenRack(ctx, w, h);
    else if (cid === "generator_unit") drawGenerator(ctx, w, h);
    else if (cid === "rescue_dog") drawRescueDog(ctx, w, h);
    else if (cid === "rock_boulder") drawRockBoulder(ctx, w, h);
    else if (cid === "rubble_pile") drawRubblePile(ctx, w, h);
    else if (cid === "collapsed_slab") drawCollapsedSlab(ctx, w, h);
    else if (cid === "collapsed_beam") drawSteelPipe(ctx, w, h);
    else if (cid === "avalanche_debris") drawAvalanche(ctx, w, h);
    else if (cid === "flame_cluster") drawFlames(ctx, w, h, t);
    else if (cid === "shore_pier") drawShorePier(ctx, w, h);
    else if (cid === "suburban_houses") drawSuburbanHouses(ctx, w, h);
    else if (cid === "city_building") drawCityBuilding(ctx, w, h);
    else if (cid === "mountain_ridge") drawMountainRidge(ctx, w, h);
    else if (cid === "jungle_canopy") drawJungleCanopy(ctx, w, h);
    else if (cid === "tree_fallen") drawTreeFallen(ctx, w, h);
    else if (cid === "crane_hook") drawRescueCapsule(ctx, w * 0.7, h * 0.8);
    else if (cid === "jackhammer_drill") drawGenericBox(ctx, w, h, "#D99C26");
    else if (cid === "mine_cage_platform") drawGenericBox(ctx, w, h, "#4E5E70");
    else if (cid === "rope_coil_guideline") rrect(ctx, -w * 0.45, -h * 0.8, w * 0.9, h * 0.8, h * 0.4, "#E69A32");
    else if (cid === "airplane_seat_row") drawGenericBox(ctx, w, h, "#3B526B");
    else if (cid === "steel_rebar") drawRubblePile(ctx, w, h);
    else if (cid === "glacier_crevasse") drawAvalanche(ctx, w, h);
    else if (cid === "canyon_walls_slot") drawRockBoulder(ctx, w, h);
    else drawGenericBox(ctx, w, h, "#4A5A6B");

    ctx.restore();
    return anchors(cid, x, y, w, h, f, pitch, sinkY);
  }

  // Water reflections beneath glowing windows, ambulance sirens on pier & helicopter searchlights
  function drawWaterReflection(ctx, id, x, y, w, h, waterlineY, t, alpha) {
    const cid = resolveId(id);
    if (waterlineY === null || waterlineY === undefined) return;
    ctx.save();
    ctx.globalCompositeOperation = "screen";
    const ry = waterlineY + 6;
    if (cid === "commuter_ferry") {
      const g = ctx.createLinearGradient(0, ry, 0, ry + h * 1.1);
      g.addColorStop(0, `rgba(246,216,140,${(0.28 * alpha).toFixed(2)})`);
      g.addColorStop(1, "rgba(246,216,140,0)");
      ctx.fillStyle = g;
      for (let k = 0; k < 5; k++) {
        const rx = x - w * 0.36 + k * w * 0.10 + Math.sin(t * 2.4 + k) * 4;
        ctx.fillRect(rx, ry, w * 0.06, h * 0.95);
      }
    } else if (cid === "ambulance" || cid === "fire_truck" || cid === "coast_guard_boat") {
      const on = Math.sin(t * 14) > 0;
      const col = on ? `rgba(255,55,70,${(0.24 * alpha).toFixed(2)})` : `rgba(45,165,255,${(0.24 * alpha).toFixed(2)})`;
      const g = ctx.createRadialGradient(x, ry + 20, 4, x, ry + 20, w * 0.9);
      g.addColorStop(0, col);
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g;
      ctx.fillRect(x - w, ry, w * 2, h * 1.6);
    } else if (cid === "helicopter" || cid === "helicopter_hoist") {
      const sx = x + Math.sin(t * 0.85) * 140;
      const g = ctx.createRadialGradient(sx, ry + 12, 4, sx, ry + 12, 130);
      g.addColorStop(0, `rgba(215,236,255,${(0.26 * alpha).toFixed(2)})`);
      g.addColorStop(1, "rgba(215,236,255,0)");
      ctx.fillStyle = g;
      ctx.fillRect(sx - 130, ry, 260, 56);
    }
    ctx.restore();
  }

  window.PropRig = {
    METRICS,
    ALIASES,
    ASSETS: Object.keys(METRICS),
    resolveId,
    has,
    metrics,
    anchors,
    draw,
    drawWaterReflection,
    lightCone,
  };
})();
