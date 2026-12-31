import * as THREE from "three";
import type { SceneState, Vec3 } from "../../schema/town_episode.schema";
import { makeGlowSprite, placeGlb } from "./glbLoader";
import {
  makeAsphaltTexture,
  makeBevelBoxGeometry,
  makeBrickBumpTexture,
  makeBrickTexture,
  makeDigitalClockTexture,
  makeSignTexture,
  makeVolumetricBeamTexture,
  makeWindowGlowTexture,
} from "./materials";
import type { TownSetInstance } from "./townSets";

function stdMat(
  colorHex: string,
  roughness = 0.78,
  metalness = 0.04,
  map?: THREE.Texture
): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color(map ? "#ffffff" : colorHex),
    map: map ?? null,
    roughness,
    metalness,
  });
}

function addGlb(
  parent: THREE.Group,
  name: Parameters<typeof placeGlb>[0],
  targetHeight: number,
  pos: [number, number, number],
  rotY = 0,
  tintHex?: string
): THREE.Group | null {
  const m = placeGlb(name, targetHeight, pos, rotY, tintHex);
  if (m) parent.add(m);
  return m;
}

function makeVolumetricCone(len: number, radiusFar: number, colorHex: string, opacity = 0.17): THREE.Mesh {
  const geo = new THREE.CylinderGeometry(0.45, radiusFar, len, 24, 1, true);
  // Orient cone along -Z starting from origin
  geo.translate(0, -len * 0.5, 0);
  geo.rotateX(Math.PI / 2);
  const mat = new THREE.MeshBasicMaterial({
    map: makeVolumetricBeamTexture(),
    color: new THREE.Color(colorHex),
    transparent: true,
    opacity,
    side: THREE.DoubleSide,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  return new THREE.Mesh(geo, mat);
}

function addWarmLampPost(parent: THREE.Group, x: number, z: number, height = 4.6): { light: THREE.PointLight; halo: THREE.Sprite } {
  const poleMat = stdMat("#1f2634", 0.4, 0.55);
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.065, 0.095, height, 10), poleMat);
  pole.position.set(x, height * 0.5, z);
  pole.castShadow = true;
  const lantern = new THREE.Mesh(
    makeBevelBoxGeometry(0.32, 0.42, 0.32, 0.03),
    new THREE.MeshBasicMaterial({ color: "#ffe3a8" })
  );
  lantern.position.set(x, height + 0.12, z);
  const cap = new THREE.Mesh(new THREE.ConeGeometry(0.28, 0.22, 6), poleMat);
  cap.position.set(x, height + 0.42, z);
  const halo = makeGlowSprite("#ffbc62", 3.2, 0.44);
  halo.position.set(x, height + 0.12, z);
  const light = new THREE.PointLight("#ffba62", 14, 16, 1.5);
  light.position.set(x, height - 0.1, z);
  parent.add(pole, lantern, cap, halo, light);
  return { light, halo };
}

function addWindowStrip(parent: THREE.Group, x: number, y: number, z: number, rotY = 0, tint = "#ffbe64"): void {
  const w = new THREE.Mesh(
    new THREE.PlaneGeometry(1.15, 1.25),
    new THREE.MeshBasicMaterial({ map: makeWindowGlowTexture(tint) })
  );
  w.position.set(x, y, z);
  w.rotation.y = rotY;
  parent.add(w);
}

/**
 * 1. HARBOR LIGHTHOUSE CLIFF (Wide Coastal Town + Pier + Animated Ocean + Towering Spinning Lighthouse Beam + Giant Sea Anchor!)
 */
export function createHarborLighthouseCliff(): TownSetInstance {
  const g = new THREE.Group();

  // Deep animated ocean extending far toward horizon
  const waterGeo = new THREE.PlaneGeometry(160, 140, 28, 24);
  waterGeo.rotateX(-Math.PI / 2);
  const waterBaseY = new Float32Array(waterGeo.attributes.position.count);
  const waterMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color("#0e2844"),
    roughness: 0.22,
    metalness: 0.18,
  });
  const water = new THREE.Mesh(waterGeo, waterMat);
  water.position.set(0, -1.65, -44);
  water.receiveShadow = true;
  g.add(water);

  // Wide stone coastal promenade & town dock (y = 0)
  const dockMat = stdMat("#4e5666", 0.84, 0.04, makeAsphaltTexture());
  const promenade = new THREE.Mesh(makeBevelBoxGeometry(36, 2.2, 16, 0.12), dockMat);
  promenade.position.set(0, -1.1, 4.0);
  promenade.receiveShadow = true;
  g.add(promenade);

  // Extending wooden harbor pier jutting out over the water toward the sea giant
  const plankMat = stdMat("#5b4432", 0.82, 0.02);
  const pierDeck = new THREE.Mesh(makeBevelBoxGeometry(7.2, 0.34, 15.5, 0.05), plankMat);
  pierDeck.position.set(-1.2, -0.17, -8.5);
  pierDeck.receiveShadow = true;
  pierDeck.castShadow = true;
  g.add(pierDeck);

  // Pier support pilings & bollards
  const pilingMat = stdMat("#3a2c22", 0.88, 0.02);
  for (const px of [-4.5, 2.1]) {
    for (let pz = -15.5; pz <= -2.5; pz += 3.2) {
      const piling = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.22, 3.2, 8), pilingMat);
      piling.position.set(px, -0.95, pz);
      g.add(piling);
    }
  }

  // Harbor town warning sign board near pier entrance
  const signMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(2.6, 1.05),
    new THREE.MeshBasicMaterial({ map: makeSignTexture("KEEP THE LIGHT ON", "HARBOR RULE") })
  );
  signMesh.position.set(-5.2, 2.35, -1.2);
  signMesh.rotation.y = 0.25;
  const signPost = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.09, 2.4, 8), pilingMat);
  signPost.position.set(-5.2, 1.2, -1.2);
  g.add(signPost, signMesh);

  // Rocky coastal headland cliff on the right supporting the Lighthouse
  const cliffMat = stdMat("#3a424d", 0.92, 0.03);
  const cliffA = new THREE.Mesh(new THREE.DodecahedronGeometry(7.8, 1), cliffMat);
  cliffA.scale.set(1.25, 0.92, 1.15);
  cliffA.position.set(11.5, 1.6, -12.0);
  cliffA.receiveShadow = true;
  cliffA.castShadow = true;
  const cliffB = new THREE.Mesh(new THREE.DodecahedronGeometry(6.2, 1), cliffMat);
  cliffB.scale.set(1.4, 0.65, 1.1);
  cliffB.position.set(14.0, 0.4, -5.5);
  cliffB.receiveShadow = true;
  g.add(cliffA, cliffB);

  // Towering striped 18.5m Lighthouse on the headland
  const lhGroup = new THREE.Group();
  lhGroup.position.set(10.8, 6.2, -11.5);
  const whiteBrick = stdMat("#e5e8f0", 0.72, 0.04, makeBrickTexture("#e5e8f0"));
  const redStripe = stdMat("#b82931", 0.70, 0.04);
  const segH = 2.6;
  for (let i = 0; i < 5; i++) {
    const rBot = 2.15 - i * 0.22;
    const rTop = 2.15 - (i + 1) * 0.22;
    const seg = new THREE.Mesh(
      new THREE.CylinderGeometry(rTop, rBot, segH, 18),
      i % 2 === 0 ? whiteBrick : redStripe
    );
    seg.position.y = i * segH + segH * 0.5;
    seg.castShadow = true;
    seg.receiveShadow = true;
    lhGroup.add(seg);
  }
  const gallery = new THREE.Mesh(new THREE.CylinderGeometry(1.68, 1.45, 0.55, 18), stdMat("#222a38", 0.45, 0.45));
  gallery.position.y = 13.2;
  const glassRoom = new THREE.Mesh(
    new THREE.CylinderGeometry(1.15, 1.15, 2.2, 16),
    new THREE.MeshBasicMaterial({ color: "#fff2c6", transparent: true, opacity: 0.85 })
  );
  glassRoom.position.y = 14.5;
  const roofDome = new THREE.Mesh(new THREE.ConeGeometry(1.55, 1.85, 16), redStripe);
  roofDome.position.y = 16.45;
  lhGroup.add(gallery, glassRoom, roofDome);

  // Sweeping 3D Volumetric Lighthouse Searchlight Assembly!
  const beamPivot = new THREE.Group();
  beamPivot.position.set(0, 14.5, 0);
  const beamCone1 = makeVolumetricCone(58, 9.5, "#fff0bd", 0.22);
  const beamCone2 = makeVolumetricCone(42, 5.2, "#ffe59e", 0.26);
  const lanternHalo = makeGlowSprite("#fff2c2", 7.8, 0.82);
  const lanternLight = new THREE.PointLight("#ffe6a0", 38, 42, 1.3);
  beamPivot.add(beamCone1, beamCone2, lanternHalo, lanternLight);
  lhGroup.add(beamPivot);
  g.add(lhGroup);

  // Bobbing wooden fishing boat with warm lantern on the water
  const boat = new THREE.Group();
  boat.position.set(-8.2, -1.35, -13.5);
  const hull = new THREE.Mesh(makeBevelBoxGeometry(2.1, 0.78, 4.6, 0.16), stdMat("#6b3c2c", 0.78, 0.04));
  const cabin = new THREE.Mesh(makeBevelBoxGeometry(1.5, 1.1, 1.5, 0.08), stdMat("#dbe2ec", 0.74, 0.04));
  cabin.position.set(0, 0.85, 0.6);
  const boatHalo = makeGlowSprite("#ffbe5c", 2.2, 0.72);
  boatHalo.position.set(0, 1.55, -1.8);
  const boatLight = new THREE.PointLight("#ffbc58", 12, 14, 1.6);
  boatLight.position.set(0, 1.55, -1.8);
  boat.add(hull, cabin, boatHalo, boatLight);
  g.add(boat);

  // Coastal village cottages along the promenade background
  addGlb(g, "building-type-b.glb", 6.2, [-11.5, 0, 5.8], Math.PI * 0.15);
  addGlb(g, "building-type-a.glb", 5.8, [-4.8, 0, 8.2], 0);
  addGlb(g, "building-type-f.glb", 6.4, [3.6, 0, 8.5], -Math.PI * 0.12);
  addGlb(g, "building-type-h.glb", 5.6, [11.2, 0, 5.5], -Math.PI * 0.35);
  addGlb(g, "tree_pineTallA.glb", 6.5, [14.5, 0.5, -1.5], 0.4);
  addGlb(g, "tree_pineDefaultA.glb", 5.4, [-13.5, 0, 1.5], 1.1);
  addGlb(g, "kaykit_city/bench.gltf", 0.95, [-6.5, 0, 0.5], 0.15);
  addGlb(g, "kaykit_city/car_stationwagon.gltf", 1.75, [6.2, 0, 3.2], Math.PI * 0.48);

  const lamps = [
    addWarmLampPost(g, -4.4, -2.2, 4.4),
    addWarmLampPost(g, 2.2, -8.8, 4.4),
    addWarmLampPost(g, 5.2, 1.0, 4.6),
  ];

  let lastSign = "";
  return {
    id: "harbor_lighthouse_cliff",
    group: g,
    isIndoor: false,
    anchors: {
      center: [-1.2, 0, -4.2],
      left: [-4.0, 0, -2.5],
      right: [2.2, 0, -2.5],
      near: [-1.2, 0, 1.5],
      far: [-1.2, 0, -14.2],
      pier_tip: [-1.2, 0, -14.8],
      promenade: [0.5, 0, 2.2],
      cliff_base: [6.8, 0, -4.0],
      boat_dock: [-8.2, -0.9, -13.5],
      sea_giant: [-1.0, -1.65, -28.0],
    },
    update(tSec: number, state: SceneState, townName: string) {
      // Gentle rolling ocean swells
      const posAttr = waterGeo.attributes.position as THREE.BufferAttribute;
      for (let i = 0; i < posAttr.count; i++) {
        const vx = posAttr.getX(i);
        const vz = posAttr.getZ(i);
        posAttr.setY(i, waterBaseY[i] + Math.sin(vx * 0.18 + tSec * 1.6) * 0.22 + Math.cos(vz * 0.14 + tSec * 1.2) * 0.18);
      }
      posAttr.needsUpdate = true;

      // Bobbing fishing boat
      boat.position.y = -1.35 + Math.sin(tSec * 1.7) * 0.14;
      boat.rotation.z = Math.sin(tSec * 1.3) * 0.045;
      boat.rotation.x = Math.cos(tSec * 1.1) * 0.025;

      // Sweeping lighthouse volumetric searchlight beam (turns OFF cleanly on blackout/searchlight_on=false!)
      const lightOn = state.searchlight_on !== false && !state.blackout;
      beamPivot.visible = lightOn;
      glassRoom.visible = lightOn;
      beamPivot.rotation.y = 0.28 + Math.sin(tSec * 0.55) * 0.72;
      beamPivot.rotation.x = -0.22;

      const lampMul = state.blackout ? 0.12 : 1.0;
      for (const lp of lamps) {
        lp.light.intensity = 14 * lampMul;
        lp.halo.visible = !state.blackout;
      }

      const txt = state.sign_text?.trim() || `${townName.toUpperCase()} HARBOR`;
      if (txt !== lastSign) {
        lastSign = txt;
        (signMesh.material as THREE.MeshBasicMaterial).map = makeSignTexture(txt, "COASTAL RULE");
        (signMesh.material as THREE.MeshBasicMaterial).needsUpdate = true;
      }
    },
  };
}

/**
 * 2. GRAND TOWN PLAZA (Massive 30m x 36m Cobblestone Town Square with Central Clocktower & Warm Buildings for Crowds!)
 */
export function createGrandTownPlaza(): TownSetInstance {
  const g = new THREE.Group();

  const cobble = stdMat("#485060", 0.84, 0.04, makeAsphaltTexture());
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(54, 58), cobble);
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  g.add(ground);

  // Decorative stone inner plaza ring
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(5.6, 8.4, 36),
    stdMat("#5d6578", 0.80, 0.04)
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.set(0, 0.02, -4.5);
  ring.receiveShadow = true;
  g.add(ring);

  // Central Monument / Clocktower Monolith at far center
  const towerGroup = new THREE.Group();
  towerGroup.position.set(0, 0, -14.5);
  const brick = stdMat("#6b5c58", 0.82, 0.04, makeBrickTexture("#6b5c58"));
  brick.bumpMap = makeBrickBumpTexture();
  brick.bumpScale = 0.03;
  const plinth = new THREE.Mesh(makeBevelBoxGeometry(5.2, 1.4, 5.2, 0.1), stdMat("#4c5363", 0.84, 0.04));
  plinth.position.y = 0.7;
  const shaft = new THREE.Mesh(makeBevelBoxGeometry(3.8, 11.2, 3.8, 0.08), brick);
  shaft.position.y = 6.8;
  shaft.castShadow = true;
  shaft.receiveShadow = true;
  const spire = new THREE.Mesh(new THREE.ConeGeometry(2.85, 4.6, 4), stdMat("#262d3d", 0.65, 0.18));
  spire.rotation.y = Math.PI / 4;
  spire.position.y = 14.6;
  const clockFace = new THREE.Mesh(
    new THREE.PlaneGeometry(2.4, 1.35),
    new THREE.MeshBasicMaterial({ map: makeDigitalClockTexture("11:59") })
  );
  clockFace.position.set(0, 10.6, 1.94);
  const clockHalo = makeGlowSprite("#ffd480", 5.2, 0.45);
  clockHalo.position.set(0, 10.6, 2.3);
  towerGroup.add(plinth, shaft, spire, clockFace, clockHalo);
  g.add(towerGroup);

  // Perimeter town buildings framing the huge square
  addGlb(g, "building-type-a.glb", 7.4, [-13.5, 0, -11.0], Math.PI * 0.45);
  addGlb(g, "building-type-d.glb", 7.2, [-14.2, 0, -2.5], Math.PI * 0.5);
  addGlb(g, "building-type-b.glb", 6.8, [-13.5, 0, 6.2], Math.PI * 0.55);
  addGlb(g, "building-type-f.glb", 7.4, [13.5, 0, -11.0], -Math.PI * 0.45);
  addGlb(g, "building-type-h.glb", 7.0, [14.2, 0, -2.5], -Math.PI * 0.5);
  addGlb(g, "building-type-a.glb", 6.8, [13.5, 0, 6.2], -Math.PI * 0.55);
  addGlb(g, "building-type-d.glb", 6.8, [-8.2, 0, -18.5], 0.12);
  addGlb(g, "building-type-b.glb", 6.8, [8.2, 0, -18.5], -0.12);

  // Warm windows along plaza facades
  for (const wz of [-10.5, -2.5, 5.5]) {
    addWindowStrip(g, -10.8, 3.2, wz, Math.PI / 2);
    addWindowStrip(g, 10.8, 3.2, wz, -Math.PI / 2);
  }

  // Plaza benches, trees, and parked cars
  addGlb(g, "kaykit_city/bench.gltf", 0.95, [-5.5, 0, -2.0], Math.PI * 0.35);
  addGlb(g, "kaykit_city/bench.gltf", 0.95, [5.5, 0, -2.0], -Math.PI * 0.35);
  addGlb(g, "kaykit_city/car_sedan.gltf", 1.75, [-9.2, 0, 4.2], 0.2);
  addGlb(g, "kaykit_city/car_hatchback.gltf", 1.7, [9.2, 0, 3.8], -0.3);
  addGlb(g, "tree-large.glb", 6.2, [-9.8, 0, -13.5], 0.4);
  addGlb(g, "tree-large.glb", 6.0, [9.8, 0, -13.5], 1.7);

  // Overhead warm town string lights crisscrossing the plaza
  const bulbMat = new THREE.MeshBasicMaterial({ color: "#ffd98c" });
  const bulbGeo = new THREE.SphereGeometry(0.11, 8, 8);
  for (const sz of [-9.0, -3.0, 3.0]) {
    for (let i = -5; i <= 5; i++) {
      const bx = i * 2.0;
      const sag = (1 - (i / 5) * (i / 5)) * 0.95;
      const bulb = new THREE.Mesh(bulbGeo, bulbMat);
      bulb.position.set(bx, 6.2 - sag, sz);
      g.add(bulb);
    }
  }

  const lamps = [
    addWarmLampPost(g, -8.2, -7.2, 4.8),
    addWarmLampPost(g, 8.2, -7.2, 4.8),
    addWarmLampPost(g, -8.2, 2.5, 4.8),
    addWarmLampPost(g, 8.2, 2.5, 4.8),
  ];

  // Town Rule Sign
  const signMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(2.8, 1.1),
    new THREE.MeshBasicMaterial({ map: makeSignTexture("TOWN SQUARE", "CURFEW RULE") })
  );
  signMesh.position.set(-4.8, 2.25, -8.8);
  signMesh.rotation.y = 0.22;
  const signPost = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 2.3, 8), stdMat("#222836", 0.5, 0.4));
  signPost.position.set(-4.8, 1.15, -8.8);
  g.add(signPost, signMesh);

  let lastClock = "";
  let lastSign = "";
  return {
    id: "grand_town_plaza",
    group: g,
    isIndoor: false,
    anchors: {
      center: [0, 0, -2.5],
      left: [-4.2, 0, -2.0],
      right: [4.2, 0, -2.0],
      near: [0, 0, 3.8],
      far: [0, 0, -10.5],
      podium: [0, 1.4, -11.6],
      crowd_center: [0, 0, -3.5],
      alley_left: [-9.2, 0, -6.5],
      alley_right: [9.2, 0, -6.5],
      clocktower: [0, 0, -13.5],
    },
    update(_tSec: number, state: SceneState, townName: string) {
      const ctxt = state.clock_time || "11:59";
      if (ctxt !== lastClock) {
        lastClock = ctxt;
        (clockFace.material as THREE.MeshBasicMaterial).map = makeDigitalClockTexture(ctxt);
        (clockFace.material as THREE.MeshBasicMaterial).needsUpdate = true;
      }
      const stxt = state.sign_text?.trim() || townName.toUpperCase();
      if (stxt !== lastSign) {
        lastSign = stxt;
        (signMesh.material as THREE.MeshBasicMaterial).map = makeSignTexture(stxt, "TOWN RULE");
        (signMesh.material as THREE.MeshBasicMaterial).needsUpdate = true;
      }
      const mul = state.blackout ? 0.1 : 1.0;
      for (const lp of lamps) {
        lp.light.intensity = 15 * mul;
        lp.halo.visible = !state.blackout;
      }
    },
  };
}

/**
 * 3. CLIFFSIDE BRIDGE FOG (Dramatic 46m Suspension Bridge over Misty Abyss with Headlight Beams & Twin Steel Towers!)
 */
export function createCliffsideBridgeFog(): TownSetInstance {
  const g = new THREE.Group();

  // Road deck suspended over dark canyon/fog
  const roadMat = stdMat("#2b313d", 0.82, 0.04, makeAsphaltTexture());
  const deck = new THREE.Mesh(makeBevelBoxGeometry(10.6, 0.75, 58, 0.08), roadMat);
  deck.position.set(0, -0.375, -14);
  deck.receiveShadow = true;
  g.add(deck);

  // Yellow dashed road center stripes
  const stripeMat = stdMat("#d8a638", 0.75, 0.02);
  for (let z = 10; z >= -38; z -= 4.2) {
    const dash = new THREE.Mesh(new THREE.PlaneGeometry(0.24, 2.0), stripeMat);
    dash.rotation.x = -Math.PI / 2;
    dash.position.set(0, 0.015, z);
    g.add(dash);
  }

  // Steel side guardrails & posts
  const steel = stdMat("#3a4456", 0.48, 0.55);
  for (const sx of [-5.0, 5.0]) {
    const railTop = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.16, 58), steel);
    railTop.position.set(sx, 1.15, -14);
    const railMid = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.12, 58), steel);
    railMid.position.set(sx, 0.65, -14);
    g.add(railTop, railMid);
    for (let z = 12; z >= -40; z -= 4.0) {
      const post = new THREE.Mesh(new THREE.BoxGeometry(0.18, 1.25, 0.18), steel);
      post.position.set(sx, 0.62, z);
      g.add(post);
    }
  }

  // Twin towering red-steel suspension bridge towers
  const towerSteel = stdMat("#8c2d34", 0.56, 0.35);
  for (const tz of [-6.5, -24.5]) {
    for (const tx of [-5.3, 5.3]) {
      const col = new THREE.Mesh(makeBevelBoxGeometry(0.95, 16.5, 0.95, 0.08), towerSteel);
      col.position.set(tx, 7.6, tz);
      col.castShadow = true;
      g.add(col);
    }
    for (const cy of [7.8, 13.8]) {
      const cross = new THREE.Mesh(makeBevelBoxGeometry(11.4, 0.85, 0.85, 0.06), towerSteel);
      cross.position.set(0, cy, tz);
      g.add(cross);
    }
    // Vertical suspender cables
    for (let cz = tz - 7; cz <= tz + 7; cz += 3.5) {
      const h = 6.0 + Math.abs(cz - tz) * 0.45;
      for (const tx of [-5.1, 5.1]) {
        const wire = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, h, 6), steel);
        wire.position.set(tx, h * 0.5 + 1.0, cz);
        g.add(wire);
      }
    }
  }

  // Abandoned car with glowing volumetric headlights piercing the bridge fog!
  addGlb(g, "kaykit_city/car_sedan.gltf", 1.75, [-2.5, 0, -2.5], Math.PI);
  const hlLeft = makeVolumetricCone(14, 2.6, "#fff0c4", 0.16);
  hlLeft.position.set(-3.1, 0.68, -4.4);
  const hlRight = makeVolumetricCone(14, 2.6, "#fff0c4", 0.16);
  hlRight.position.set(-1.9, 0.68, -4.4);
  const hlLight = new THREE.PointLight("#ffe8b0", 16, 18, 1.5);
  hlLight.position.set(-2.5, 1.0, -5.8);
  g.add(hlLeft, hlRight, hlLight);

  addGlb(g, "kaykit_city/car_stationwagon.gltf", 1.75, [2.6, 0, -14.5], 0.12);

  // Bridge sign
  const signMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(3.2, 1.1),
    new THREE.MeshBasicMaterial({ map: makeSignTexture("DO NOT STOP ON BRIDGE", "HIGHWAY 9") })
  );
  signMesh.position.set(0, 7.8, -6.02);
  g.add(signMesh);

  const lamps = [
    addWarmLampPost(g, -4.6, 3.0, 4.6),
    addWarmLampPost(g, 4.6, -9.0, 4.6),
    addWarmLampPost(g, -4.6, -21.0, 4.6),
  ];

  let lastSign = "";
  return {
    id: "cliffside_bridge_fog",
    group: g,
    isIndoor: false,
    anchors: {
      center: [0, 0, -3.5],
      left: [-3.2, 0, -3.5],
      right: [3.2, 0, -3.5],
      near: [0, 0, 3.5],
      far: [0, 0, -18.5],
      bridge_mid: [0, 0, -11.0],
      bridge_far: [0, 0, -26.0],
      car_spot: [-1.2, 0, -1.5],
      railing_edge: [4.2, 0, -4.5],
      abyss_giant: [0, -7.5, -30.0],
    },
    update(tSec: number, state: SceneState, townName: string) {
      const mul = state.blackout ? 0.12 : 1.0;
      const flick = state.lamp_flicker ? 0.8 + 0.2 * Math.sin(tSec * 9.5) : 1.0;
      for (const lp of lamps) {
        lp.light.intensity = 15 * mul * flick;
        lp.halo.visible = !state.blackout;
      }
      const txt = state.sign_text?.trim() || `${townName.toUpperCase()} BRIDGE`;
      if (txt !== lastSign) {
        lastSign = txt;
        (signMesh.material as THREE.MeshBasicMaterial).map = makeSignTexture(txt, "CROSSING RULE");
        (signMesh.material as THREE.MeshBasicMaterial).needsUpdate = true;
      }
    },
  };
}

/**
 * 4. MIDNIGHT CEMETERY GATES (Expansive Misty Graveyard, Gothic Iron Archway, Headstones, Crypts & Hilltop Chapel!)
 */
export function createMidnightCemeteryGates(): TownSetInstance {
  const g = new THREE.Group();

  // Dark mossy earth + winding gravel path
  const grass = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), stdMat("#1f2d27", 0.94, 0.02));
  grass.rotation.x = -Math.PI / 2;
  grass.receiveShadow = true;
  const path = new THREE.Mesh(new THREE.PlaneGeometry(4.4, 42), stdMat("#484c56", 0.90, 0.02, makeAsphaltTexture()));
  path.rotation.x = -Math.PI / 2;
  path.position.set(0, 0.015, -8);
  path.receiveShadow = true;
  g.add(grass, path);

  // Gothic stone entrance pillars & wrought-iron arch
  const stoneMat = stdMat("#4c5260", 0.86, 0.04, makeBrickTexture("#4c5260"));
  const ironMat = stdMat("#181c24", 0.44, 0.6);
  for (const px of [-2.8, 2.8]) {
    const pillar = new THREE.Mesh(makeBevelBoxGeometry(1.1, 4.4, 1.1, 0.08), stoneMat);
    pillar.position.set(px, 2.2, -1.5);
    pillar.castShadow = true;
    const cap = new THREE.Mesh(new THREE.ConeGeometry(0.82, 0.8, 4), stoneMat);
    cap.rotation.y = Math.PI / 4;
    cap.position.set(px, 4.8, -1.5);
    g.add(pillar, cap);
  }
  const archBar = new THREE.Mesh(new THREE.TorusGeometry(2.8, 0.12, 8, 20, Math.PI), ironMat);
  archBar.position.set(0, 4.3, -1.5);
  g.add(archBar);

  // Iron perimeter fence flanking the pillars
  for (const side of [-1, 1]) {
    for (let i = 0; i < 6; i++) {
      const fx = side * (4.1 + i * 1.45);
      const bar = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 2.4, 6), ironMat);
      bar.position.set(fx, 1.2, -1.5);
      g.add(bar);
    }
    const rail = new THREE.Mesh(new THREE.BoxGeometry(8.8, 0.1, 0.1), ironMat);
    rail.position.set(side * 7.8, 2.2, -1.5);
    g.add(rail);
  }

  // 20 weathered headstones scattered across left & right fields
  const graveMat = stdMat("#5b6270", 0.88, 0.04);
  for (let i = 0; i < 20; i++) {
    const side = i % 2 === 0 ? -1 : 1;
    const row = Math.floor(i / 2);
    const gx = side * (3.6 + (row % 3) * 2.6 + ((i * 7) % 10) * 0.12);
    const gz = -4.5 - Math.floor(row / 3) * 3.8 - (i % 4) * 0.75;
    const h = 1.05 + (i % 3) * 0.32;
    const slab = new THREE.Mesh(makeBevelBoxGeometry(0.75, h, 0.22, 0.06), graveMat);
    slab.position.set(gx, h * 0.5, gz);
    slab.rotation.y = ((i % 5) - 2) * 0.08;
    slab.rotation.z = ((i % 3) - 1) * 0.04;
    slab.castShadow = true;
    slab.receiveShadow = true;
    g.add(slab);
  }

  // Distant Hilltop Chapel silhouette with glowing amber stained-glass window
  const chapel = new THREE.Group();
  chapel.position.set(0, 0, -22.5);
  const chapelBody = new THREE.Mesh(makeBevelBoxGeometry(8.2, 6.2, 9.5, 0.1), stoneMat);
  chapelBody.position.y = 3.1;
  chapelBody.castShadow = true;
  const chapelRoof = new THREE.Mesh(new THREE.ConeGeometry(6.6, 4.4, 4), stdMat("#222836", 0.72, 0.12));
  chapelRoof.rotation.y = Math.PI / 4;
  chapelRoof.position.y = 8.4;
  const steeple = new THREE.Mesh(new THREE.ConeGeometry(1.4, 5.2, 4), stdMat("#1e2430", 0.7, 0.14));
  steeple.rotation.y = Math.PI / 4;
  steeple.position.set(0, 12.2, 1.5);
  const stainedGlass = new THREE.Mesh(
    new THREE.PlaneGeometry(1.8, 3.2),
    new THREE.MeshBasicMaterial({ map: makeWindowGlowTexture("#ff9848") })
  );
  stainedGlass.position.set(0, 3.8, 4.78);
  const chapelHalo = makeGlowSprite("#ff9642", 4.6, 0.45);
  chapelHalo.position.set(0, 3.8, 5.2);
  chapel.add(chapelBody, chapelRoof, steeple, stainedGlass, chapelHalo);
  g.add(chapel);

  // Dark pine trees framing the cemetery
  addGlb(g, "tree_pineTallA.glb", 8.0, [-11.5, 0, -6.5], 0.3);
  addGlb(g, "tree_pineTallA.glb", 8.5, [11.5, 0, -8.5], 1.4);
  addGlb(g, "tree_pineRoundA.glb", 6.8, [-9.5, 0, -16.0], 2.1);
  addGlb(g, "tree_pineDefaultA.glb", 7.2, [9.5, 0, -17.0], 0.8);

  const lamps = [
    addWarmLampPost(g, -3.1, -0.5, 3.8),
    addWarmLampPost(g, 3.1, -0.5, 3.8),
    addWarmLampPost(g, -2.6, -11.5, 3.8),
  ];

  // Gate rule plaque
  const signMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(2.6, 0.95),
    new THREE.MeshBasicMaterial({ map: makeSignTexture("LEAVE BEFORE 12:00", "CEMETERY RULE") })
  );
  signMesh.position.set(0, 4.55, -1.32);
  g.add(signMesh);

  let lastSign = "";
  return {
    id: "midnight_cemetery_gates",
    group: g,
    isIndoor: false,
    anchors: {
      center: [0, 0, -4.5],
      left: [-4.2, 0, -5.5],
      right: [4.2, 0, -5.5],
      near: [0, 0, 2.2],
      far: [0, 0, -15.0],
      gate_arch: [0, 0, -1.5],
      chapel_steps: [0, 0, -16.5],
      grave_row: [-5.5, 0, -8.5],
      crypt_shadow: [5.8, 0, -12.0],
    },
    update(_tSec: number, state: SceneState, townName: string) {
      const mul = state.blackout ? 0.12 : 1.0;
      for (const lp of lamps) {
        lp.light.intensity = 12 * mul;
        lp.halo.visible = !state.blackout;
      }
      const txt = state.sign_text?.trim() || `${townName.toUpperCase()} CEMETERY`;
      if (txt !== lastSign) {
        lastSign = txt;
        (signMesh.material as THREE.MeshBasicMaterial).map = makeSignTexture(txt, "GRAVEYARD RULE");
        (signMesh.material as THREE.MeshBasicMaterial).needsUpdate = true;
      }
    },
  };
}
