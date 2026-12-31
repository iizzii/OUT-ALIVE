import * as THREE from "three";
import type { SceneState, TownSetId, Vec3, WeatherType } from "../../schema/town_episode.schema";
import {
  createCliffsideBridgeFog,
  createGrandTownPlaza,
  createHarborLighthouseCliff,
  createMidnightCemeteryGates,
} from "./megaArenas";
import {
  makeFlameSprite,
  makeGlowSprite,
  makeRealWoodFloorMaterial,
  placeGlb,
} from "./glbLoader";
import {
  makeAsphaltTexture,
  makeBevelBoxGeometry,
  makeBrickBumpTexture,
  makeBrickTexture,
  makeDigitalClockTexture,
  makeDoorPanelTexture,
  makeSignTexture,
  makeStudTexture,
  makeVolumetricBeamTexture,
  makeWallpaperTexture,
  makeWindowGlowTexture,
} from "./materials";

export interface TownSetInstance {
  id: TownSetId;
  group: THREE.Group;
  anchors: Record<string, Vec3>;
  isIndoor: boolean;
  update: (tSec: number, state: SceneState, townName: string, hasWindowActor?: boolean) => void;
}

function stdMat(
  colorHex: string,
  roughness = 0.78,
  metalness = 0.02,
  map?: THREE.Texture
): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color(map ? "#ffffff" : colorHex),
    map: map ?? null,
    roughness,
    metalness,
  });
}

function subtleFlicker(tSec: number, enabled: boolean): number {
  if (!enabled) return 1.0;
  const hum = 0.92 + 0.08 * Math.sin(tSec * 4.5);
  const dip = Math.sin(tSec * 1.9) > 0.94 ? 0.72 : 1.0;
  return hum * dip;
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

function addWallFloorAO(parent: THREE.Group, width: number, pos: [number, number, number], rotY = 0): void {
  const m = new THREE.Mesh(
    new THREE.PlaneGeometry(width, 0.55),
    new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.28, depthWrite: false })
  );
  m.rotation.x = -Math.PI / 2;
  m.rotation.z = rotY;
  m.position.set(pos[0], pos[1] + 0.008, pos[2]);
  parent.add(m);
}

/** Soft volumetric god-ray light shaft (for windows, open night doorways & ceiling lamps!). */
function makeVolumetricShaft(
  width: number,
  height: number,
  colorHex: string,
  opacity = 0.14
): THREE.Mesh {
  const mat = new THREE.MeshBasicMaterial({
    map: makeVolumetricBeamTexture(),
    color: new THREE.Color(colorHex),
    transparent: true,
    opacity,
    side: THREE.DoubleSide,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  return new THREE.Mesh(new THREE.PlaneGeometry(width, height), mat);
}

/** Warm glowing window panes + cozy porch glow for Kenney houses so night streets glow like cinema! */
function addHouseWarmGlow(parent: THREE.Group, x: number, z: number, facingSign: number): void {
  const winMat = new THREE.MeshBasicMaterial({
    map: makeWindowGlowTexture("#ffbe64"),
  });
  const w1 = new THREE.Mesh(new THREE.PlaneGeometry(1.15, 1.25), winMat);
  const w2 = new THREE.Mesh(new THREE.PlaneGeometry(1.15, 1.25), winMat);
  if (facingSign === 0) {
    w1.position.set(x - 1.35, 2.35, z + 2.75);
    w2.position.set(x + 1.35, 2.35, z + 2.75);
  } else {
    w1.position.set(x + facingSign * 2.72, 2.2, z - 1.15);
    w1.rotation.y = facingSign > 0 ? Math.PI / 2 : -Math.PI / 2;
    w2.position.set(x + facingSign * 2.72, 2.2, z + 1.15);
    w2.rotation.y = facingSign > 0 ? Math.PI / 2 : -Math.PI / 2;
  }
  const glow = makeGlowSprite("#ffbc62", 2.6, 0.38);
  glow.position.set(
    facingSign === 0 ? x : x + facingSign * 2.9,
    2.4,
    facingSign === 0 ? z + 3.0 : z
  );
  const pt = new THREE.PointLight("#ffbc62", 5.5, 8.5, 1.8);
  pt.position.copy(glow.position);
  parent.add(w1, w2, glow, pt);
}

function buildStreetLamp(x: number, z: number, facingX = 1): {
  group: THREE.Group;
  light: THREE.PointLight;
  halo: THREE.Sprite;
} {
  const g = new THREE.Group();
  g.position.set(x, 0, z);
  const iron = stdMat("#202633", 0.36, 0.65);

  const base = new THREE.Mesh(makeBevelBoxGeometry(0.38, 0.50, 0.38, 0.03), iron);
  base.position.y = 0.25;
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.068, 0.095, 4.9, 12), iron);
  pole.position.y = 2.70;
  pole.castShadow = true;

  const arm = new THREE.Mesh(makeBevelBoxGeometry(0.95, 0.08, 0.08, 0.02), iron);
  arm.position.set(facingX * 0.45, 5.05, 0);
  const hood = new THREE.Mesh(makeBevelBoxGeometry(0.48, 0.14, 0.38, 0.03), iron);
  hood.position.set(facingX * 0.86, 5.02, 0);

  const lanternGlass = new THREE.Mesh(
    makeBevelBoxGeometry(0.28, 0.34, 0.28, 0.03),
    new THREE.MeshStandardMaterial({
      color: "#fff0c8",
      emissive: "#ffbf5e",
      emissiveIntensity: 1.75,
      roughness: 0.2,
    })
  );
  lanternGlass.position.set(facingX * 0.86, 4.82, 0);

  const halo = makeGlowSprite("#ffcb78", 2.0, 0.48);
  halo.position.set(facingX * 0.86, 4.82, 0);

  const shaft = makeVolumetricShaft(2.2, 4.4, "#ffcf85", 0.12);
  shaft.position.set(facingX * 0.86, 2.6, 0);

  const light = new THREE.PointLight("#ffc470", 9.5, 11, 1.75);
  light.position.set(facingX * 0.86, 4.55, 0);

  g.add(base, pole, arm, hood, lanternGlass, halo, shaft, light);
  return { group: g, light, halo };
}

function buildDoorAssembly(
  colorHex: string,
  recessHex: string,
  glowHex: string,
  frameHex = "#33221c",
  withAlcove = true
): {
  group: THREE.Group;
  hinge: THREE.Group;
  crackLight: THREE.PointLight;
} {
  const g = new THREE.Group();
  const frameMat = stdMat(frameHex, 0.62, 0.04);
  const doorTex = makeDoorPanelTexture(colorHex, recessHex);
  const doorMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color("#ffffff"),
    map: doorTex,
    bumpMap: doorTex,
    bumpScale: 0.048,
    roughness: 0.56,
    metalness: 0.05,
  });
  const handleMat = new THREE.MeshStandardMaterial({
    color: "#ecc054",
    roughness: 0.22,
    metalness: 0.88,
    envMapIntensity: 1.7,
  });

  const postL = new THREE.Mesh(makeBevelBoxGeometry(0.32, 3.65, 0.46, 0.04), frameMat);
  postL.position.set(-1.12, 1.825, 0);
  const postR = postL.clone();
  postR.position.x = 1.12;
  const lintel = new THREE.Mesh(makeBevelBoxGeometry(2.64, 0.38, 0.52, 0.05), frameMat);
  lintel.position.set(0, 3.70, 0);
  g.add(postL, postR, lintel);

  if (withAlcove) {
    const alcoveMat = stdMat("#090b14", 0.90, 0.02);
    const back = new THREE.Mesh(new THREE.PlaneGeometry(2.0, 3.55), alcoveMat);
    back.position.set(0, 1.78, -1.65);
    const glowMist = new THREE.Mesh(
      new THREE.PlaneGeometry(1.85, 3.35),
      new THREE.MeshBasicMaterial({ color: glowHex, transparent: true, opacity: 0.22, depthWrite: false })
    );
    glowMist.position.set(0, 1.75, -1.15);
    g.add(back, glowMist);
  }

  const hinge = new THREE.Group();
  hinge.position.set(-0.96, 0, 0.02);
  const leaf = new THREE.Mesh(makeBevelBoxGeometry(1.92, 3.48, 0.15, 0.025), doorMat);
  leaf.position.set(0.96, 1.74, 0);
  leaf.castShadow = true;
  leaf.receiveShadow = true;
  const knob = new THREE.Mesh(new THREE.SphereGeometry(0.095, 16, 14), handleMat);
  knob.position.set(1.70, 1.60, 0.14);
  const plate = new THREE.Mesh(makeBevelBoxGeometry(0.12, 0.30, 0.035, 0.01), handleMat);
  plate.position.set(1.70, 1.56, 0.09);
  hinge.add(leaf, knob, plate);

  const crackLight = new THREE.PointLight(glowHex, 4.5, 9, 1.45);
  crackLight.position.set(0, 1.85, 0.65);

  g.add(hinge, crackLight);
  return { group: g, hinge, crackLight };
}

function buildGiftBox(x: number, y: number, z: number, size: number, boxHex: string, ribHex: string, rotY = 0): THREE.Group {
  const g = new THREE.Group();
  g.position.set(x, y + size / 2, z);
  g.rotation.y = rotY;
  const b = new THREE.Mesh(makeBevelBoxGeometry(size, size, size, 0.02), stdMat(boxHex, 0.62));
  b.castShadow = true;
  const r1 = new THREE.Mesh(makeBevelBoxGeometry(size * 1.04, size * 1.04, size * 0.18, 0.01), stdMat(ribHex, 0.42));
  const r2 = new THREE.Mesh(makeBevelBoxGeometry(size * 0.18, size * 1.04, size * 1.04, 0.01), stdMat(ribHex, 0.42));
  g.add(b, r1, r2);
  return g;
}

/**
 * 1. Suburban Night Street — Lived-in Christmas neighborhood!
 * Textured Kenney suburban houses close on BOTH sides + hero glowing house dead-ahead,
 * KayKit parked cars along raised snow curbs, fire hydrant, bench, bushes, fences, pines & glowing string lights!
 */
function createSuburbanNightStreet(): TownSetInstance {
  const group = new THREE.Group();

  const lawn = new THREE.Mesh(
    new THREE.PlaneGeometry(80, 80),
    stdMat("#d6e4f7", 0.78, 0.01, makeStudTexture("#d6e4f7", 22, 22))
  );
  lawn.rotation.x = -Math.PI / 2;
  lawn.receiveShadow = true;
  group.add(lawn);

  const road = new THREE.Mesh(
    new THREE.PlaneGeometry(4.4, 70),
    stdMat("#232a3a", 0.38, 0.10, makeAsphaltTexture(1, 10))
  );
  road.rotation.x = -Math.PI / 2;
  road.position.y = 0.02;
  road.receiveShadow = true;
  group.add(road);

  // Crisp raised beveled concrete sidewalks + snow banks along curbs
  const curbMat = stdMat("#b8c8de", 0.72, 0.02);
  for (const sx of [-2.85, 2.85]) {
    const sw = new THREE.Mesh(makeBevelBoxGeometry(1.35, 0.18, 70, 0.03), curbMat);
    sw.position.set(sx, 0.09, 0);
    sw.receiveShadow = true;
    group.add(sw);
  }

  // Real textured CC0 Kenney Suburban Houses lining BOTH sides of the 9:16 portrait vista!
  const houseModels: Parameters<typeof placeGlb>[0][] = [
    "building-type-a.glb",
    "building-type-b.glb",
    "building-type-d.glb",
    "building-type-f.glb",
    "building-type-h.glb",
  ];
  const zRows = [2.2, -5.0, -12.2];
  for (let i = 0; i < zRows.length; i++) {
    const z = zRows[i];
    addGlb(group, houseModels[i % houseModels.length], 5.8, [-6.1, 0, z], Math.PI / 2);
    addHouseWarmGlow(group, -6.1, z, 1);

    addGlb(group, houseModels[(i + 2) % houseModels.length], 5.8, [6.1, 0, z - 1.8], -Math.PI / 2);
    addHouseWarmGlow(group, 6.1, z - 1.8, -1);
  }

  // Hero Glowing Christmas Suburban House anchoring the snowy T-junction directly behind Sam!
  addGlb(group, "building-type-b.glb", 6.5, [0.4, 0, -16.8], 0);
  addHouseWarmGlow(group, 0.4, -16.8, 0);

  // KAYKIT PARKED SUBURBAN CARS, HYDRANT, BENCH & WINTER BUSHES (instant lived-in neighborhood realism!)
  addGlb(group, "kaykit_city/car_sedan.gltf", 1.38, [-1.62, 0.02, -5.8], 0.04);
  addGlb(group, "kaykit_city/car_stationwagon.gltf", 1.42, [1.62, 0.02, -10.8], Math.PI - 0.05);
  addGlb(group, "kaykit_city/firehydrant.gltf", 0.68, [-2.38, 0.16, -2.6], 0.2);
  addGlb(group, "kaykit_city/bench.gltf", 0.65, [2.75, 0.16, -6.6], -Math.PI / 2);
  addGlb(group, "kaykit_city/trash_A.gltf", 0.62, [-3.1, 0.16, -0.4], 0.3);
  for (const [bx, bz] of [[-3.3, 1.2], [3.3, -1.8], [-3.2, -7.8], [3.3, -8.5], [-2.9, -13.2], [2.8, -13.6]]) {
    addGlb(group, "kaykit_city/bush.gltf", 0.85, [bx, 0, bz], bx * 1.1, "#c8dcf2");
  }

  // Festive hanging Christmas string lights crisscrossing overhead across the lane!
  const bulbColors = ["#ffd266", "#ff5959", "#6ec6ff", "#ffd266", "#7be88c"];
  for (const lz of [-3.5, -9.2]) {
    for (let k = -4; k <= 4; k++) {
      const bx = k * 0.65;
      const sag = (1 - (k / 4) ** 2) * 0.55;
      const b = new THREE.Mesh(
        new THREE.SphereGeometry(0.08, 10, 10),
        new THREE.MeshBasicMaterial({ color: bulbColors[Math.abs(k) % bulbColors.length] })
      );
      b.position.set(bx, 4.4 - sag, lz);
      group.add(b);
    }
  }

  // White picket fences & snow-dusted pines lining yards
  for (let z = 4; z >= -14; z -= 2.8) {
    addGlb(group, "fence.glb", 0.92, [-3.65, 0, z], Math.PI / 2);
    addGlb(group, "fence.glb", 0.92, [3.65, 0, z], Math.PI / 2);
  }
  const pineSpots: [number, number, number][] = [
    [-4.1, -2.0, 3.8], [4.1, -3.5, 4.2], [-4.0, -8.8, 4.8], [4.0, -10.0, 4.6],
    [-3.2, -14.8, 5.5], [3.4, -15.2, 5.8], [-1.8, -19.5, 6.4], [2.4, -19.5, 6.2],
  ];
  for (const [px, pz, ph] of pineSpots) {
    addGlb(group, ph > 5.0 ? "tree_pineTallA.glb" : "tree_pineDefaultA.glb", ph, [px, 0, pz], px * 0.7);
  }

  const lamps = [
    buildStreetLamp(-2.55, -1.6, 1),
    buildStreetLamp(2.55, -7.2, -1),
    buildStreetLamp(-2.55, -12.6, 1),
  ];
  for (const l of lamps) group.add(l.group);

  // Town Rules Sign clearly tucked beside right sidewalk
  const signGroup = new THREE.Group();
  signGroup.position.set(2.15, 0, -3.2);
  signGroup.rotation.y = -0.35;
  const postMat = stdMat("#573e2c", 0.80);
  const pL = new THREE.Mesh(makeBevelBoxGeometry(0.11, 2.0, 0.11, 0.02), postMat);
  pL.position.set(-0.72, 1.0, 0);
  const pR = pL.clone();
  pR.position.x = 0.72;
  const signFaceMat = new THREE.MeshStandardMaterial({
    map: makeSignTexture("WELCOME TO HOLLOW FROST", "OBEY THE TOWN RULE"),
    roughness: 0.72,
  });
  const board = new THREE.Mesh(makeBevelBoxGeometry(1.85, 0.96, 0.10, 0.02), postMat);
  board.position.set(0, 1.65, 0);
  const face = new THREE.Mesh(new THREE.PlaneGeometry(1.74, 0.86), signFaceMat);
  face.position.set(0, 1.65, 0.056);
  signGroup.add(pL, pR, board, face);
  group.add(signGroup);

  let lastSignKey = "";

  return {
    id: "suburban_night_street",
    group,
    isIndoor: false,
    anchors: {
      center: [0, 0, 0.6],
      left: [-1.1, 0, 0.6],
      right: [1.1, 0, 0.6],
      near: [0, 0, 2.6],
      far: [0, 0, -8.5],
      sidewalk_left: [-2.7, 0, 0.8],
      sidewalk_right: [2.7, 0, 0.8],
      lamppost: [-1.8, 0, -1.2],
      sign: [1.9, 0, -2.5],
      street_mid: [0, 0, -2.4],
    },
    update(tSec, state, townName) {
      const signText = state.sign_text ?? "";
      const signKey = `${townName}|${signText}`;
      if (signKey !== lastSignKey) {
        signFaceMat.map = makeSignTexture(`WELCOME TO ${townName}`, signText || "NEVER BREAK THE RULE");
        signFaceMat.needsUpdate = true;
        lastSignKey = signKey;
      }
      const flick = subtleFlicker(tSec, Boolean(state.lamp_flicker));
      lamps[0].light.intensity = 9.5 * flick;
      lamps[0].halo.material.opacity = 0.48 * flick;
    },
  };
}

/** 2. Ceremony Two Doors */
function createCeremonyTwoDoors(): TownSetInstance {
  const group = new THREE.Group();

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(50, 50),
    stdMat("#3b4152", 0.68, 0.04, makeBrickTexture("#3d4354", 14, 14))
  );
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  group.add(floor);

  const runner = new THREE.Mesh(makeBevelBoxGeometry(2.2, 0.04, 14, 0.01), stdMat("#821d2b", 0.85));
  runner.position.set(0, 0.02, 2.0);
  group.add(runner);

  const wallMat = stdMat("#404657", 0.84, 0.02, makeBrickTexture("#444b5e", 8, 4));
  const topWall = new THREE.Mesh(makeBevelBoxGeometry(16, 2.5, 0.9, 0.05), wallMat);
  topWall.position.set(0, 4.95, -3.5);
  const midPillar = new THREE.Mesh(makeBevelBoxGeometry(2.6, 6.4, 1.15, 0.05), wallMat);
  midPillar.position.set(0, 3.2, -3.45);
  const leftWall = new THREE.Mesh(makeBevelBoxGeometry(4.6, 6.4, 0.9, 0.05), wallMat);
  leftWall.position.set(-5.8, 3.2, -3.5);
  const rightWall = leftWall.clone();
  rightWall.position.x = 5.8;
  group.add(topWall, midPillar, leftWall, rightWall);

  const l1 = buildStreetLamp(-4.5, 2.5, 1);
  const l2 = buildStreetLamp(4.5, 2.5, -1);
  group.add(l1.group, l2.group);

  const redDoor = buildDoorAssembly("#c91c2b", "#85101a", "#ff4757", "#2b161a", true);
  redDoor.group.position.set(-2.45, 0, -3.05);
  const greyDoor = buildDoorAssembly("#757e8f", "#535b6b", "#9ec4f0", "#20242d", true);
  greyDoor.group.position.set(2.45, 0, -3.05);
  group.add(redDoor.group, greyDoor.group);

  for (let i = -3; i <= 3; i++) addGlb(group, "tree_pineTallA.glb", 6.2, [i * 3.6, 0, -9.2], i);

  return {
    id: "ceremony_two_doors",
    group,
    isIndoor: false,
    anchors: {
      center: [0, 0, 1.2],
      left: [-1.2, 0, 0.4],
      right: [1.2, 0, 0.4],
      near: [0, 0, 4.0],
      far: [0, 0, -1.6],
      door_red: [-2.45, 0, -1.0],
      door_grey: [2.45, 0, -1.0],
      doorman_spot: [0, 0, -1.65],
    },
    update(tSec, state) {
      const ro = Number(state.red_door_open ?? 0);
      const go = Number(state.grey_door_open ?? 0);
      redDoor.hinge.rotation.y = -ro * 1.45;
      greyDoor.hinge.rotation.y = -go * 1.45;
      redDoor.crackLight.intensity = 4.5 + ro * 10 + Math.sin(tSec * 2.2) * 0.4;
      greyDoor.crackLight.intensity = 3.5 + go * 12 + Math.cos(tSec * 1.8) * 0.35;
      const flick = subtleFlicker(tSec, Boolean(state.lamp_flicker));
      l1.light.intensity = 9.5 * flick;
      l2.light.intensity = 9.5 * flick;
    },
  };
}

/**
 * 3. Living Room Midnight — LUSH KAYKIT STYLIZED INTERIOR!
 * Plush KayKit couch_pillows (true hiding occlusion in s03b!), armchair_pillows, decorated cabinets & wall shelves,
 * framed wall portraits, striped KayKit rug, animated 3D fireplace + rising ember sparks, & volumetric doorway moonlight!
 */
function createLivingRoomMidnight(): TownSetInstance {
  const group = new THREE.Group();

  // Real 1K PBR Hardwood Floor (wider non-repetitive planks!)
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(14, 14),
    makeRealWoodFloorMaterial("#9e7556", 2.6, 2.6)
  );
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  group.add(floor);

  // Cozy KayKit Striped Rug anchoring center living room (eliminates wood tiling monotony!)
  const kayRug = addGlb(group, "kaykit_furniture/rug_rectangle_stripes_A.gltf", 0.045, [-0.05, 0.005, -0.35], 0);
  if (kayRug) kayRug.scale.set(2.4, 1.0, 2.2);

  // Matte patterned wallpaper + crisp architectural wainscoting, chair rail & crown molding
  const wallMat = stdMat("#3a4257", 0.90, 0.0, makeWallpaperTexture("#40485e", "#343b4f", 6, 2));
  const trimMat = stdMat("#e8e4dc", 0.65, 0.0);
  const bwLeft = new THREE.Mesh(makeBevelBoxGeometry(2.6, 5.4, 0.35, 0.03), wallMat);
  bwLeft.position.set(-4.7, 2.7, -4.0);
  const bwRight = new THREE.Mesh(makeBevelBoxGeometry(7.2, 5.4, 0.35, 0.03), wallMat);
  bwRight.position.set(2.2, 2.7, -4.0);
  const bwTop = new THREE.Mesh(makeBevelBoxGeometry(2.4, 1.75, 0.35, 0.03), wallMat);
  bwTop.position.set(-2.4, 4.55, -4.0);
  const leftWall = new THREE.Mesh(makeBevelBoxGeometry(0.35, 5.4, 12, 0.03), wallMat);
  leftWall.position.set(-5.8, 2.7, 1.0);
  const rightWall = leftWall.clone();
  rightWall.position.x = 5.8;
  const ceiling = new THREE.Mesh(makeBevelBoxGeometry(12, 0.3, 12, 0.02), stdMat("#292f3e", 0.92));
  ceiling.position.set(0, 5.35, 1.0);
  const baseR = new THREE.Mesh(makeBevelBoxGeometry(7.2, 0.88, 0.40, 0.02), trimMat);
  baseR.position.set(2.2, 0.44, -3.96);
  const chairRail = new THREE.Mesh(makeBevelBoxGeometry(7.2, 0.09, 0.46, 0.015), trimMat);
  chairRail.position.set(2.2, 0.92, -3.94);
  const crown = new THREE.Mesh(makeBevelBoxGeometry(11.6, 0.24, 0.44, 0.02), trimMat);
  crown.position.set(0, 5.15, -3.92);
  group.add(bwLeft, bwRight, bwTop, leftWall, rightWall, ceiling, baseR, chairRail, crown);
  addWallFloorAO(group, 11.4, [0, 0, -3.65], 0);
  addWallFloorAO(group, 11.4, [-5.45, 0, 1.0], Math.PI / 2);
  addWallFloorAO(group, 11.4, [5.45, 0, 1.0], Math.PI / 2);

  // Snowy yard + glowing pines visible through the front doorway + volumetric moonlight shaft!
  const porchOut = new THREE.Mesh(new THREE.PlaneGeometry(18, 14), stdMat("#cfe0f5", 0.78));
  porchOut.rotation.x = -Math.PI / 2;
  porchOut.position.set(-2.4, -0.02, -9.5);
  group.add(porchOut);
  addGlb(group, "tree_pineDefaultA.glb", 4.8, [-4.2, 0, -8.5], 0.4);
  addGlb(group, "tree_pineTallA.glb", 5.8, [-0.8, 0, -10.0], -0.6);

  const frontDoor = buildDoorAssembly("#523022", "#341c13", "#8cb8ff", "#e8e4dc", false);
  frontDoor.group.position.set(-2.4, 0, -3.95);
  group.add(frontDoor.group);

  // Volumetric cold blue moonlight shaft slanting through open front doorway when Santa arrives!
  const doorMoonShaft = makeVolumetricShaft(2.2, 4.6, "#88bfff", 0.0);
  doorMoonShaft.position.set(-1.95, 1.65, -2.55);
  doorMoonShaft.rotation.set(0.55, 0.25, -0.18);
  group.add(doorMoonShaft);

  // --- LUSH KAYKIT STYLIZED LIVING ROOM FURNITURE & LIVED-IN CLUTTER! ---
  // Plush KayKit couch_pillows on right-foreground: rotated so backrest faces -Z/+X for true hiding occlusion in s03b,
  // while leaving center/left 100% unobstructed for s07-s10!
  addGlb(group, "kaykit_furniture/couch_pillows.gltf", 0.96, [2.15, 0, 1.55], -Math.PI * 0.78);
  addGlb(group, "kaykit_furniture/armchair_pillows.gltf", 0.92, [-3.85, 0, 0.35], Math.PI * 0.38);
  addGlb(group, "kaykit_furniture/table_low.gltf", 0.42, [-0.15, 0, -1.65], 0.04);
  addGlb(group, "kaykit_furniture/book_set.gltf", 0.28, [-0.48, 0.42, -1.62], 0.35);
  addGlb(group, "kaykit_furniture/pictureframe_standing_A.gltf", 0.32, [0.32, 0.42, -1.72], -0.4);
  addGlb(group, "kaykit_furniture/cabinet_medium_decorated.gltf", 1.52, [-4.85, 0, -2.35], Math.PI / 2);
  addGlb(group, "kaykit_furniture/shelf_B_large_decorated.gltf", 0.65, [-4.25, 2.55, -3.72], 0);
  addGlb(group, "kaykit_furniture/lamp_standing.gltf", 1.98, [-4.35, 0, -0.85], 0);
  addGlb(group, "kaykit_furniture/pictureframe_large_A.gltf", 0.95, [-0.95, 2.55, -3.78], 0);
  addGlb(group, "kaykit_furniture/pictureframe_medium.gltf", 0.78, [2.30, 2.65, -3.78], 0);
  addGlb(group, "kaykit_furniture/cactus_medium_A.gltf", 0.78, [4.65, 0, -0.55], 0.5);
  addGlb(group, "stairs.glb", 2.50, [4.75, 0, 3.1], -Math.PI / 2);

  // --- REAL ANIMATED 3D BRICK FIREPLACE WITH BUMP RELIEF, CHARRED LOGS, FLAMES & RISING SPARKS! ---
  const fpGroup = new THREE.Group();
  fpGroup.position.set(0.55, 0, -3.48);
  const brickMat = new THREE.MeshStandardMaterial({
    color: "#ffffff",
    map: makeBrickTexture("#7d4038", 3, 3),
    bumpMap: makeBrickBumpTexture(3, 3),
    bumpScale: 0.085,
    roughness: 0.88,
    metalness: 0.0,
  });
  const surroundBrickMat = new THREE.MeshStandardMaterial({
    color: "#ffffff",
    map: makeBrickTexture("#7d4038", 1.2, 2.2),
    bumpMap: makeBrickBumpTexture(1.2, 2.2),
    bumpScale: 0.085,
    roughness: 0.88,
    metalness: 0.0,
  });
  const hearth = new THREE.Mesh(makeBevelBoxGeometry(2.55, 0.22, 0.96, 0.03), stdMat("#9b9fa8", 0.82));
  hearth.position.set(0, 0.11, 0.18);
  hearth.receiveShadow = true;
  const surroundL = new THREE.Mesh(makeBevelBoxGeometry(0.56, 1.85, 0.74, 0.03), surroundBrickMat);
  surroundL.position.set(-0.90, 1.04, 0);
  surroundL.castShadow = true;
  surroundL.receiveShadow = true;
  const surroundR = surroundL.clone();
  surroundR.position.x = 0.90;
  const chimneyBreast = new THREE.Mesh(makeBevelBoxGeometry(2.36, 3.45, 0.70, 0.04), brickMat);
  chimneyBreast.position.set(0, 3.65, -0.02);
  const mantel = new THREE.Mesh(makeBevelBoxGeometry(2.74, 0.20, 0.92, 0.03), stdMat("#472b1c", 0.62));
  mantel.position.set(0, 2.02, 0.10);
  mantel.castShadow = true;
  const firebox = new THREE.Mesh(makeBevelBoxGeometry(1.38, 1.72, 0.56, 0.02), stdMat("#110f14", 0.95));
  firebox.position.set(0, 1.0, -0.14);

  const logMat = stdMat("#2b1b14", 0.92);
  const log1 = new THREE.Mesh(new THREE.CylinderGeometry(0.085, 0.095, 0.92, 10), logMat);
  log1.rotation.set(0.25, 0.15, Math.PI / 2 - 0.18);
  log1.position.set(0, 0.34, 0.05);
  const log2 = new THREE.Mesh(new THREE.CylinderGeometry(0.075, 0.085, 0.86, 10), logMat);
  log2.rotation.set(-0.22, -0.35, Math.PI / 2 + 0.24);
  log2.position.set(0.04, 0.42, 0.02);
  const log3 = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.08, 0.74, 10), logMat);
  log3.rotation.set(0.15, 0.55, Math.PI / 2 + 0.12);
  log3.position.set(-0.08, 0.38, 0.12);

  const coalBed = new THREE.Mesh(
    new THREE.SphereGeometry(0.36, 12, 8),
    new THREE.MeshBasicMaterial({ color: "#ff5c1a" })
  );
  coalBed.scale.set(1.4, 0.30, 0.75);
  coalBed.position.set(0, 0.27, 0.06);

  const flames: { sp: THREE.Sprite; baseX: number; baseY: number; w: number; h: number; phase: number }[] = [
    { sp: makeFlameSprite(0.46, 0.82, 0.95), baseX: 0.0, baseY: 0.66, w: 0.46, h: 0.82, phase: 0.0 },
    { sp: makeFlameSprite(0.34, 0.62, 0.88), baseX: -0.22, baseY: 0.58, w: 0.34, h: 0.62, phase: 1.7 },
    { sp: makeFlameSprite(0.36, 0.66, 0.88), baseX: 0.22, baseY: 0.60, w: 0.36, h: 0.66, phase: 3.1 },
    { sp: makeFlameSprite(0.28, 0.52, 0.82), baseX: -0.10, baseY: 0.54, w: 0.28, h: 0.52, phase: 4.5 },
    { sp: makeFlameSprite(0.26, 0.50, 0.82), baseX: 0.12, baseY: 0.56, w: 0.26, h: 0.50, phase: 2.3 },
  ];
  for (const fl of flames) {
    fl.sp.position.set(fl.baseX, fl.baseY, 0.10);
    fpGroup.add(fl.sp);
  }

  // Rising glowing fireplace ember sparks!
  const sparks: { mesh: THREE.Mesh; seed: number }[] = [];
  const sparkMat = new THREE.MeshBasicMaterial({ color: "#ffc266" });
  const sparkGeo = new THREE.SphereGeometry(0.022, 6, 6);
  for (let i = 0; i < 10; i++) {
    const sp = new THREE.Mesh(sparkGeo, sparkMat);
    fpGroup.add(sp);
    sparks.push({ mesh: sp, seed: i * 0.73 });
  }

  const fireHalo = makeGlowSprite("#ff8f36", 2.2, 0.62);
  fireHalo.position.set(0, 0.68, 0.35);
  const floorGlowMat = new THREE.MeshBasicMaterial({
    map: makeGlowSprite("#ff8c30", 1, 1).material.map,
    color: "#ff9538",
    transparent: true,
    opacity: 0.30,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const floorPool = new THREE.Mesh(new THREE.PlaneGeometry(3.6, 2.8), floorGlowMat);
  floorPool.rotation.x = -Math.PI / 2;
  floorPool.position.set(0, 0.04, 1.45);

  const fireLight = new THREE.PointLight("#ff7c28", 12.5, 9.0, 1.7);
  fireLight.position.set(0, 0.92, 1.10);
  const fireRimSpot = new THREE.SpotLight("#ff7b24", 15, 9.5, Math.PI / 3.0, 0.7, 1.5);
  fireRimSpot.position.set(0.2, 1.1, 0.9);
  const fireRimTarget = new THREE.Object3D();
  fireRimTarget.position.set(0.6, 0.9, 4.2);
  fireRimSpot.target = fireRimTarget;
  fpGroup.add(hearth, surroundL, surroundR, chimneyBreast, mantel, firebox, log1, log2, log3, coalBed, fireHalo, floorPool, fireLight, fireRimSpot, fireRimTarget);

  // Garland, mantel candles, stockings & KayKit mantel framed portrait
  const garland = new THREE.Mesh(makeBevelBoxGeometry(2.55, 0.14, 0.18, 0.05), stdMat("#215235", 0.88));
  garland.position.set(0, 2.15, 0.44);
  fpGroup.add(garland);
  for (const sx of [-0.66, 0, 0.66]) {
    const cuff = new THREE.Mesh(makeBevelBoxGeometry(0.24, 0.10, 0.10, 0.02), stdMat("#f0f4fa", 0.88));
    cuff.position.set(sx, 1.90, 0.49);
    const sock = new THREE.Mesh(makeBevelBoxGeometry(0.20, 0.36, 0.09, 0.03), stdMat("#c2202e", 0.82));
    sock.position.set(sx, 1.68, 0.49);
    const toe = new THREE.Mesh(makeBevelBoxGeometry(0.28, 0.16, 0.09, 0.04), stdMat("#c2202e", 0.82));
    toe.position.set(sx + 0.06, 1.54, 0.49);
    fpGroup.add(cuff, sock, toe);
  }
  const artFrame = new THREE.Mesh(makeBevelBoxGeometry(1.48, 1.06, 0.10, 0.025), stdMat("#c9993c", 0.28, 0.72));
  artFrame.position.set(0, 3.16, 0.37);
  const artCanvas = new THREE.Mesh(new THREE.PlaneGeometry(1.28, 0.86), stdMat("#3a5985", 0.80));
  artCanvas.position.set(0, 3.16, 0.428);
  fpGroup.add(artFrame, artCanvas);
  group.add(fpGroup);

  // Glowing Decorated Christmas Tree + Wrapped Gift Boxes!
  addGlb(group, "tree_pineDefaultA.glb", 3.85, [3.45, 0, -2.55], 0.3);
  const ornamentColors = ["#ff5252", "#ffd54f", "#5ecaff", "#ff9e52"];
  for (let i = 0; i < 18; i++) {
    const ang = i * 1.18;
    const h = 1.0 + (i / 18) * 2.48;
    const rad = 0.94 - (i / 18) * 0.62;
    const bulb = new THREE.Mesh(
      new THREE.SphereGeometry(0.08, 10, 10),
      new THREE.MeshBasicMaterial({ color: ornamentColors[i % ornamentColors.length] })
    );
    bulb.position.set(3.45 + Math.cos(ang) * rad, h, -2.55 + Math.sin(ang) * rad);
    group.add(bulb);
  }
  const star = new THREE.Mesh(new THREE.OctahedronGeometry(0.22, 0), new THREE.MeshBasicMaterial({ color: "#ffe787" }));
  star.position.set(3.45, 3.98, -2.55);
  const starHalo = makeGlowSprite("#ffe078", 1.2, 0.60);
  starHalo.position.set(3.45, 3.98, -2.55);
  const treeLight = new THREE.PointLight("#ffbe66", 4.8, 8.5, 1.7);
  treeLight.position.set(2.9, 2.2, -1.7);
  group.add(
    star,
    starHalo,
    treeLight,
    buildGiftBox(2.75, 0, -1.65, 0.44, "#c92c3a", "#ffd54f", 0.3),
    buildGiftBox(3.40, 0, -1.42, 0.36, "#366ec7", "#f4f7fc", -0.4),
    buildGiftBox(2.45, 0, -2.25, 0.34, "#277d52", "#ff5252", 0.6)
  );

  // Subtle localized warm KayKit floor lamp
  const lampHalo = makeGlowSprite("#ffd285", 1.3, 0.44);
  lampHalo.position.set(-4.35, 1.85, -0.85);
  const roomLight = new THREE.PointLight("#ffc878", 3.4, 9.5, 1.8);
  roomLight.position.set(-3.6, 2.4, -0.6);
  group.add(lampHalo, roomLight);

  return {
    id: "living_room_midnight",
    group,
    isIndoor: true,
    anchors: {
      center: [0, 0, -0.3],
      left: [-0.88, 0, -0.35],
      right: [0.82, 0, 0.15],
      near: [0.1, 0, 2.0],
      far: [-2.1, 0, -2.5],
      // Seated RIGHT behind the plush KayKit couch_pillows so the sofa occludes torso cleanly in s03b!
      couch_behind: [2.42, 0, 2.08],
      couch_front: [0.15, 0, 0.35],
      front_door: [-2.15, 0, -2.55],
      tree: [2.4, 0, -1.5],
    },
    update(tSec, state) {
      const fo = Number(state.front_door_open ?? 0);
      frontDoor.hinge.rotation.y = -fo * 1.35;
      frontDoor.crackLight.intensity = 2.5 + fo * 8.0;
      (doorMoonShaft.material as THREE.MeshBasicMaterial).opacity = fo * 0.18;
      const flick = subtleFlicker(tSec, Boolean(state.lamp_flicker));
      roomLight.intensity = 3.4 * flick;

      const firePulse = 1.0 + 0.14 * Math.sin(tSec * 9.2) + 0.08 * Math.cos(tSec * 15.7);
      fireLight.intensity = 12.5 * firePulse;
      fireRimSpot.intensity = 15.0 * firePulse;
      floorGlowMat.opacity = 0.28 * firePulse;
      fireHalo.material.opacity = 0.58 * firePulse;
      for (const fl of flames) {
        const s = 0.88 + 0.24 * Math.sin(tSec * 10.5 + fl.phase);
        fl.sp.scale.set(fl.w * (0.94 + 0.12 * Math.cos(tSec * 8 + fl.phase)), fl.h * s, 1);
        fl.sp.position.x = fl.baseX + Math.sin(tSec * 6.5 + fl.phase) * 0.035;
        fl.sp.position.y = fl.baseY + (s - 1) * 0.14;
      }
      for (const sp of sparks) {
        const p = (tSec * 0.65 + sp.seed) % 1;
        sp.mesh.position.set(
          Math.sin(p * 6.0 + sp.seed * 5) * 0.28,
          0.42 + p * 1.15,
          0.06 + Math.cos(p * 5.0 + sp.seed) * 0.12
        );
        sp.mesh.scale.setScalar(1 - p * 0.8);
      }
      treeLight.intensity = 4.8 + Math.sin(tSec * 2.8) * 0.5;
    },
  };
}

/**
 * 4. Bedroom Window Midnight — Cozy KayKit Bedroom + Volumetric Moonlight Shaft + Snowy Street View!
 */
function createBedroomWindowMidnight(): TownSetInstance {
  const group = new THREE.Group();

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(11, 11),
    makeRealWoodFloorMaterial("#966c50", 2.6, 2.6)
  );
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  group.add(floor);

  const ovalRug = addGlb(group, "kaykit_furniture/rug_oval_A.gltf", 0.04, [0.45, 0.005, 0.45], 0.1);
  if (ovalRug) ovalRug.scale.set(1.85, 1.0, 1.85);

  const wallMat = stdMat("#34415c", 0.90, 0.0, makeWallpaperTexture("#3a4966", "#2f3c56", 5, 2));
  const trimMat = stdMat("#eae6de", 0.65, 0.0);
  const wallL = new THREE.Mesh(makeBevelBoxGeometry(3.2, 5.2, 0.35, 0.03), wallMat);
  wallL.position.set(-3.2, 2.6, -3.2);
  const wallR = new THREE.Mesh(makeBevelBoxGeometry(3.2, 5.2, 0.35, 0.03), wallMat);
  wallR.position.set(3.2, 2.6, -3.2);
  const wallTop = new THREE.Mesh(makeBevelBoxGeometry(3.4, 1.35, 0.35, 0.03), wallMat);
  wallTop.position.set(0, 4.55, -3.2);
  const wallBot = new THREE.Mesh(makeBevelBoxGeometry(3.4, 1.15, 0.35, 0.03), wallMat);
  wallBot.position.set(0, 0.575, -3.2);
  const sideL = new THREE.Mesh(makeBevelBoxGeometry(0.35, 5.2, 10, 0.03), wallMat);
  sideL.position.set(-4.65, 2.6, 1.5);
  const sideR = sideL.clone();
  sideR.position.x = 4.65;
  const baseBack = new THREE.Mesh(makeBevelBoxGeometry(9.4, 0.24, 0.42, 0.02), trimMat);
  baseBack.position.set(0, 0.12, -3.14);
  group.add(wallL, wallR, wallTop, wallBot, sideL, sideR, baseBack);
  addWallFloorAO(group, 9.2, [0, 0, -2.9], 0);

  // Detailed framed window + reflective winter glass + diagonal volumetric moonlight rays!
  const sill = new THREE.Mesh(makeBevelBoxGeometry(3.5, 0.15, 0.54, 0.02), trimMat);
  sill.position.set(0, 1.16, -3.14);
  const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 4.0, 10).rotateZ(Math.PI / 2), stdMat("#302826", 0.4, 0.6));
  rod.position.set(0, 4.05, -2.92);
  const barV = new THREE.Mesh(makeBevelBoxGeometry(0.07, 2.75, 0.10, 0.01), trimMat);
  barV.position.set(0, 2.52, -3.2);
  const barH = new THREE.Mesh(makeBevelBoxGeometry(3.2, 0.07, 0.10, 0.01), trimMat);
  barH.position.set(0, 2.52, -3.2);
  const glassPane = new THREE.Mesh(
    new THREE.PlaneGeometry(3.15, 2.7),
    new THREE.MeshStandardMaterial({
      color: "#a8d0ff",
      transparent: true,
      opacity: 0.16,
      roughness: 0.08,
      metalness: 0.35,
      depthWrite: false,
    })
  );
  glassPane.position.set(0, 2.52, -3.18);
  const curtMat = stdMat("#283961", 0.88);
  const curtL = new THREE.Mesh(makeBevelBoxGeometry(0.58, 3.1, 0.18, 0.05), curtMat);
  curtL.position.set(-1.55, 2.55, -2.95);
  const curtR = curtL.clone();
  curtR.position.x = 1.55;

  // Volumetric moonlight rays streaming diagonally from window onto bedroom floor!
  const moonRay1 = makeVolumetricShaft(2.2, 4.8, "#9ac6ff", 0.13);
  moonRay1.position.set(-0.2, 1.85, -1.6);
  moonRay1.rotation.set(0.62, 0.12, -0.08);
  group.add(sill, rod, barV, barH, glassPane, curtL, curtR, moonRay1);

  // Snowy neighborhood outside window (glowing neighbor house, parked KayKit car, pines, streetlamp!)
  const outGround = new THREE.Mesh(new THREE.PlaneGeometry(34, 24), stdMat("#cfe0f7", 0.78));
  outGround.rotation.x = -Math.PI / 2;
  outGround.position.set(0, -0.02, -13);
  const outLamp = buildStreetLamp(1.05, -6.5, -1);
  group.add(outGround, outLamp.group);
  addGlb(group, "building-type-d.glb", 5.8, [-1.4, 0, -10.4], 0.25);
  addHouseWarmGlow(group, -1.4, -10.4, 0);
  addGlb(group, "kaykit_city/car_hatchback.gltf", 1.35, [0.4, 0, -7.8], Math.PI / 2 + 0.15);
  addGlb(group, "tree_pineDefaultA.glb", 4.6, [-2.4, 0, -7.2], 0.4);
  addGlb(group, "tree_pineTallA.glb", 5.4, [1.8, 0, -7.8], -0.4);

  // KAYKIT BEDROOM FURNITURE + DECORATED SHELVES + WALL PORTRAITS + TEDDY BEAR!
  addGlb(group, "kaykit_furniture/bed_single_A.gltf", 0.80, [-2.45, 0, -0.95], 0);
  addGlb(group, "bear.glb", 0.42, [-2.30, 0.56, -1.45], 0.45);
  addGlb(group, "kaykit_furniture/cabinet_small_decorated.gltf", 0.92, [-0.95, 0, -2.15], 0);
  addGlb(group, "kaykit_furniture/lamp_table.gltf", 0.50, [-0.72, 0.92, -2.15], 0);
  addGlb(group, "kaykit_furniture/shelf_B_small_decorated.gltf", 0.80, [2.70, 2.35, -2.85], 0);
  addGlb(group, "kaykit_furniture/cabinet_medium_decorated.gltf", 1.45, [2.65, 0, -2.55], 0);
  addGlb(group, "kaykit_furniture/pictureframe_large_B.gltf", 0.85, [-2.95, 2.55, -2.96], 0);
  addGlb(group, "kaykit_furniture/pictureframe_small_A.gltf", 0.55, [2.45, 3.35, -2.96], 0);
  addGlb(group, "desk.glb", 0.76, [3.25, 0, 0.5], -Math.PI / 2);
  addGlb(group, "kaykit_furniture/chair_A_wood.gltf", 0.90, [2.45, 0, 0.5], -Math.PI / 2);

  // Glowing Digital Alarm Clock + Warm Bedside Lamp Halo
  const clockBody = new THREE.Mesh(makeBevelBoxGeometry(0.36, 0.18, 0.20, 0.02), stdMat("#171920", 0.45, 0.25));
  clockBody.position.set(-1.12, 1.01, -1.96);
  const clockFaceMat = new THREE.MeshBasicMaterial({ map: makeDigitalClockTexture("11:59") });
  const clockFace = new THREE.Mesh(new THREE.PlaneGeometry(0.30, 0.13), clockFaceMat);
  clockFace.position.set(-1.12, 1.01, -1.855);
  const lampHalo = makeGlowSprite("#ffd285", 1.1, 0.48);
  lampHalo.position.set(-0.72, 1.34, -2.15);
  const deskLight = new THREE.PointLight("#ffc778", 5.8, 9.5, 1.6);
  deskLight.position.set(-0.5, 1.65, -1.4);
  group.add(clockBody, clockFace, lampHalo, deskLight);

  const shadowWatcher = new THREE.Group();
  const sMat = new THREE.MeshBasicMaterial({ color: "#07080d" });
  const sBody = new THREE.Mesh(makeBevelBoxGeometry(1.0, 2.2, 0.5, 0.05), sMat);
  sBody.position.y = 1.1;
  const sHead = new THREE.Mesh(makeBevelBoxGeometry(0.7, 0.7, 0.7, 0.08), sMat);
  sHead.position.y = 2.55;
  shadowWatcher.add(sBody, sHead);
  shadowWatcher.position.set(0.3, 0, -7.2);
  shadowWatcher.visible = false;
  group.add(shadowWatcher);

  let lastClock = "11:59";

  return {
    id: "bedroom_window_midnight",
    group,
    isIndoor: true,
    anchors: {
      center: [0.15, 0, 0.35],
      left: [-1.05, 0, 0.35],
      right: [1.25, 0, 0.35],
      near: [0.15, 0, 2.1],
      far: [0, 0, -2.0],
      bed_edge: [-1.1, 0, 0.3],
      window_inside: [-0.2, 0, -1.7],
      window_outside: [0.25, 0, -6.5],
      clock: [-1.12, 1.01, -1.96],
    },
    update(_tSec, state, _townName, hasWindowActor = false) {
      if (state.clock_time && state.clock_time !== lastClock) {
        clockFaceMat.map = makeDigitalClockTexture(state.clock_time);
        clockFaceMat.needsUpdate = true;
        lastClock = state.clock_time;
      }
      shadowWatcher.visible = Boolean(state.reveal_shadow_outside) && !hasWindowActor;
    },
  };
}

/** 5. Town Square Fog */
function createTownSquareFog(): TownSetInstance {
  const group = new THREE.Group();
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(60, 60),
    stdMat("#3c4352", 0.72, 0.04, makeBrickTexture("#3f4656", 16, 16))
  );
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  group.add(floor);

  const towerMat = stdMat("#57494e", 0.84, 0.02, makeBrickTexture("#5c4d53", 4, 8));
  const tower = new THREE.Mesh(makeBevelBoxGeometry(4.2, 12.5, 4.2, 0.08), towerMat);
  tower.position.set(0, 6.25, -10.5);
  const spire = new THREE.Mesh(new THREE.ConeGeometry(3.2, 4.2, 4), stdMat("#222633", 0.72));
  spire.rotation.y = Math.PI / 4;
  spire.position.set(0, 14.5, -10.5);
  const dial = new THREE.Mesh(new THREE.CircleGeometry(1.15, 24), new THREE.MeshBasicMaterial({ color: "#ffe9b0" }));
  dial.position.set(0, 9.6, -8.35);
  group.add(tower, spire, dial);

  const l1 = buildStreetLamp(-3.8, -1.8, 1);
  const l2 = buildStreetLamp(3.8, -3.5, -1);
  group.add(l1.group, l2.group);

  return {
    id: "town_square_fog",
    group,
    isIndoor: false,
    anchors: { center: [0, 0, 0], left: [-1.2, 0, 0.2], right: [1.2, 0, 0.2], near: [0, 0, 3.4], far: [0, 0, -6.5] },
    update(tSec, state) {
      const flick = subtleFlicker(tSec, Boolean(state.lamp_flicker));
      l1.light.intensity = 9.5 * flick;
    },
  };
}

/**
 * 6. Upstairs Hallway / Corridor — KayKit Portraits, Missing Family Photo Mark, Console Lamp,
 * Dusty Ceiling Light Cones, & Heavy Framed Mahogany Third Door with Interlocked Iron Chains & Gleaming Brass Padlock!
 */
function createSchoolCorridor(): TownSetInstance {
  const group = new THREE.Group();

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(7.2, 26),
    makeRealWoodFloorMaterial("#91674c", 2.0, 6.5)
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.z = -5;
  floor.receiveShadow = true;
  group.add(floor);

  const runner = new THREE.Mesh(makeBevelBoxGeometry(2.0, 0.03, 22, 0.01), stdMat("#75222d", 0.92));
  runner.position.set(0, 0.018, -5.5);
  runner.receiveShadow = true;
  group.add(runner);

  const wallMat = stdMat("#3a4554", 0.90, 0.0, makeWallpaperTexture("#3f4b5c", "#35404f", 6, 2));
  const trimMat = stdMat("#d8cfc2", 0.72, 0.0);
  const ceil = new THREE.Mesh(makeBevelBoxGeometry(7.4, 0.25, 26, 0.02), stdMat("#262d38", 0.92));
  ceil.position.set(0, 4.5, -5);
  const wL = new THREE.Mesh(makeBevelBoxGeometry(0.3, 4.6, 26, 0.02), wallMat);
  wL.position.set(-3.1, 2.3, -5);
  const wR = wL.clone();
  wR.position.x = 3.1;
  const wBack = new THREE.Mesh(makeBevelBoxGeometry(6.8, 4.6, 0.4, 0.02), wallMat);
  wBack.position.set(0, 2.3, -11.5);
  const wainL = new THREE.Mesh(makeBevelBoxGeometry(0.36, 1.05, 26, 0.02), trimMat);
  wainL.position.set(-3.06, 0.525, -5);
  const wainR = wainL.clone();
  wainR.position.x = 3.06;
  const crownL = new THREE.Mesh(makeBevelBoxGeometry(0.40, 0.18, 26, 0.02), trimMat);
  crownL.position.set(-3.04, 4.35, -5);
  const crownR = crownL.clone();
  crownR.position.x = 3.04;
  group.add(ceil, wL, wR, wBack, wainL, wainR, crownL, crownR);
  addWallFloorAO(group, 24, [-2.75, 0, -5], Math.PI / 2);
  addWallFloorAO(group, 24, [2.75, 0, -5], Math.PI / 2);

  // Side bedroom doors + KayKit hallway framed family portraits + console table & lamp!
  const sideDoorMat = stdMat("#5e3c2a", 0.62, 0.04, makeDoorPanelTexture("#5e3c2a", "#3e261a"));
  for (const dz of [-1.0, -5.5, -9.2]) {
    for (const sx of [-2.92, 2.92]) {
      const f = new THREE.Mesh(makeBevelBoxGeometry(0.14, 3.05, 1.68, 0.02), stdMat("#472e21", 0.68));
      f.position.set(sx, 1.525, dz);
      const d = new THREE.Mesh(makeBevelBoxGeometry(0.18, 2.86, 1.48, 0.02), sideDoorMat);
      d.position.set(sx, 1.43, dz);
      group.add(f, d);
    }
  }
  // KayKit framed portraits & eerie faded empty photo rectangle on the hallway walls!
  addGlb(group, "kaykit_furniture/pictureframe_medium.gltf", 0.85, [-2.90, 2.35, -3.2], Math.PI / 2);
  addGlb(group, "kaykit_furniture/pictureframe_small_A.gltf", 0.65, [2.90, 2.35, -3.2], -Math.PI / 2);
  addGlb(group, "kaykit_furniture/pictureframe_medium.gltf", 0.85, [2.90, 2.35, -7.4], -Math.PI / 2);
  // Subtle eerie unfaded wallpaper mark where a missing child portrait used to hang!
  const missingMark = new THREE.Mesh(
    new THREE.PlaneGeometry(0.68, 0.86),
    new THREE.MeshStandardMaterial({ color: "#505d73", roughness: 0.92 })
  );
  missingMark.position.set(-2.92, 2.35, -7.4);
  missingMark.rotation.y = Math.PI / 2;
  group.add(missingMark);

  addGlb(group, "kaykit_furniture/table_small.gltf", 0.78, [2.35, 0, -7.4], -Math.PI / 2);
  addGlb(group, "kaykit_furniture/lamp_table.gltf", 0.48, [2.35, 0.78, -7.4], 0);
  addGlb(group, "pottedPlant.glb", 1.05, [-2.35, 0, -7.4], 0.3);

  // HEAVY ARCHITECTURAL FRAMED MAHOGANY THIRD DOOR + INTERLOCKED 3D IRON CHAINS & GLEAMING BRASS PADLOCK!
  const endDoor = buildDoorAssembly("#4d1f24", "#2b0f13", "#ff3b4a", "#261614", false);
  endDoor.group.position.set(0, 0, -11.18);

  const ironMat = new THREE.MeshStandardMaterial({
    color: "#222630",
    roughness: 0.32,
    metalness: 0.88,
    envMapIntensity: 1.6,
  });
  const brassMat = new THREE.MeshStandardMaterial({
    color: "#f2c34b",
    roughness: 0.18,
    metalness: 0.92,
    envMapIntensity: 2.1,
  });
  const steelMat = new THREE.MeshStandardMaterial({
    color: "#cdd9e8",
    roughness: 0.16,
    metalness: 0.94,
    envMapIntensity: 2.1,
  });

  const bar = new THREE.Mesh(makeBevelBoxGeometry(2.26, 0.14, 0.09, 0.02), ironMat);
  bar.position.set(0, 1.68, -11.02);
  const bracketL = new THREE.Mesh(makeBevelBoxGeometry(0.22, 0.34, 0.14, 0.02), ironMat);
  bracketL.position.set(-1.08, 1.68, -11.02);
  const bracketR = bracketL.clone();
  bracketR.position.x = 1.08;
  group.add(bar, bracketL, bracketR);

  // Cinema-round 48-segment forged steel chain links & padlock shackle (ZERO hexagonal edges in s11b macro!)
  const linkCount = 21;
  for (let i = 0; i < linkCount; i++) {
    const t = (i / (linkCount - 1)) * 2 - 1;
    const link = new THREE.Mesh(new THREE.TorusGeometry(0.064, 0.020, 24, 48), ironMat);
    const sag = (1 - t * t) * 0.25;
    link.position.set(t * 0.94, 1.70 - sag, -10.89 + (1 - Math.abs(t)) * 0.03);
    link.rotation.y = i % 2 === 0 ? 0.14 : Math.PI / 2;
    link.rotation.z = -t * 0.42;
    group.add(link);
  }

  const padlock = new THREE.Group();
  padlock.position.set(0.0, 1.28, -10.86);
  const shackle = new THREE.Mesh(new THREE.TorusGeometry(0.095, 0.026, 24, 48, Math.PI), steelMat);
  shackle.position.set(0, 0.16, 0);
  const lockBody = new THREE.Mesh(makeBevelBoxGeometry(0.28, 0.30, 0.10, 0.03), brassMat);
  const keyholeCircle = new THREE.Mesh(
    new THREE.CircleGeometry(0.028, 14),
    new THREE.MeshBasicMaterial({ color: "#120d08" })
  );
  keyholeCircle.position.set(0, 0.02, 0.055);
  const keyholeSlot = new THREE.Mesh(
    new THREE.PlaneGeometry(0.022, 0.07),
    new THREE.MeshBasicMaterial({ color: "#120d08" })
  );
  keyholeSlot.position.set(0, -0.04, 0.055);
  padlock.add(shackle, lockBody, keyholeCircle, keyholeSlot);
  const lockGlint = new THREE.PointLight("#ffe6b0", 4.0, 3.0, 1.5);
  lockGlint.position.set(0.32, 1.62, -10.35);
  group.add(lockGlint);

  // Grounded crimson light seeping physically from underneath the locked door crack!
  const floorCrack = new THREE.Mesh(
    new THREE.PlaneGeometry(1.88, 0.07),
    new THREE.MeshBasicMaterial({ color: "#ff3344" })
  );
  floorCrack.position.set(0, 0.045, -11.08);
  const redSpillMat = new THREE.MeshBasicMaterial({
    map: makeGlowSprite("#ff2838", 1, 1).material.map,
    color: "#ff2838",
    transparent: true,
    opacity: 0.48,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const redFloorSpill = new THREE.Mesh(new THREE.PlaneGeometry(2.6, 2.2), redSpillMat);
  redFloorSpill.rotation.x = -Math.PI / 2;
  redFloorSpill.position.set(0, 0.036, -10.15);
  endDoor.crackLight.position.set(0, 0.25, -10.75);
  group.add(endDoor.group, padlock, floorCrack, redFloorSpill);

  // Hanging ceiling pendant fixtures + dusty volumetric light cones!
  const hallLights: THREE.PointLight[] = [];
  for (const z of [-1.0, -5.2, -9.2]) {
    const cord = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, 0.65, 8), stdMat("#1a1c24", 0.5));
    cord.position.set(0, 4.1, z);
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.15, 12, 12), new THREE.MeshBasicMaterial({ color: "#ffe9b8" }));
    bulb.position.set(0, 3.74, z);
    const halo = makeGlowSprite("#ffd68a", 1.8, 0.52);
    halo.position.set(0, 3.72, z);
    const cone = makeVolumetricShaft(2.2, 3.4, "#ffe2a8", 0.09);
    cone.position.set(0, 2.05, z);
    const pl = new THREE.PointLight("#ffd699", 10, 11, 1.4);
    pl.position.set(0, 3.55, z);
    hallLights.push(pl);
    group.add(cord, bulb, halo, cone, pl);
  }

  return {
    id: "school_corridor",
    group,
    isIndoor: true,
    anchors: {
      center: [0, 0, -5.8],
      left: [-1.0, 0, -5.8],
      right: [1.0, 0, -5.8],
      near: [0, 0, -2.0],
      far: [0, 0, -9.2],
      corridor_far: [0, 0, -10.8],
      padlock_close: [0, 1.38, -10.86],
    },
    update(tSec, state) {
      const flick = subtleFlicker(tSec, Boolean(state.lamp_flicker));
      hallLights[1].intensity = 10 * flick;
      endDoor.crackLight.intensity = 6.0 + Math.sin(tSec * 2.5) * 1.0;
      // Subtle eerie rattle on the locked brass padlock!
      padlock.rotation.z = Math.sin(tSec * 14) * 0.025;
    },
  };
}

/** 7. Dark Woods Edge */
function createDarkWoodsEdge(): TownSetInstance {
  const group = new THREE.Group();
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(70, 70), stdMat("#c4d4e8", 0.78));
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  group.add(ground);

  const trail = new THREE.Mesh(new THREE.PlaneGeometry(3.2, 50), stdMat("#473b32", 0.88));
  trail.rotation.x = -Math.PI / 2;
  trail.position.y = 0.02;
  group.add(trail);

  const pinePos: [number, number, number][] = [
    [-3.4, -2.5, 5.2], [3.6, -2.0, 5.6], [-5.0, -6.0, 6.2], [4.8, -6.5, 5.8],
    [-2.8, -9.5, 6.8], [2.9, -10.5, 6.4], [-6.2, -11.0, 7.2], [6.0, -12.0, 6.8],
  ];
  for (const [px, pz, ph] of pinePos) addGlb(group, "tree_pineTallA.glb", ph, [px, 0, pz], px);

  const loneLamp = buildStreetLamp(-2.5, 2.0, 1);
  group.add(loneLamp.group);

  return {
    id: "dark_woods_edge",
    group,
    isIndoor: false,
    anchors: { center: [0, 0, 0], left: [-1.2, 0, 0.5], right: [1.2, 0, 0.5], near: [0, 0, 3.0], far: [0, 0, -9.0], woods_edge: [0, 0, -7.5] },
    update(tSec, state) {
      const flick = subtleFlicker(tSec, Boolean(state.lamp_flicker));
      loneLamp.light.intensity = 9.5 * flick;
    },
  };
}

export function buildTownSet(id: TownSetId): TownSetInstance {
  switch (id) {
    case "suburban_night_street":
      return createSuburbanNightStreet();
    case "ceremony_two_doors":
      return createCeremonyTwoDoors();
    case "living_room_midnight":
      return createLivingRoomMidnight();
    case "bedroom_window_midnight":
      return createBedroomWindowMidnight();
    case "town_square_fog":
      return createTownSquareFog();
    case "school_corridor":
      return createSchoolCorridor();
    case "dark_woods_edge":
      return createDarkWoodsEdge();
    case "harbor_lighthouse_cliff":
      return createHarborLighthouseCliff();
    case "grand_town_plaza":
      return createGrandTownPlaza();
    case "cliffside_bridge_fog":
      return createCliffsideBridgeFog();
    case "midnight_cemetery_gates":
      return createMidnightCemeteryGates();
  }
}

export class WeatherSystem {
  readonly group = new THREE.Group();
  private points: THREE.Points;
  private geo: THREE.BufferGeometry;
  private mat: THREE.PointsMaterial;
  private basePos: Float32Array;
  private seeds: Float32Array;
  private count = 480;

  constructor() {
    this.basePos = new Float32Array(this.count * 3);
    const pos = new Float32Array(this.count * 3);
    this.seeds = new Float32Array(this.count);
    let s = 1337;
    const rand = () => {
      s = (s * 1664525 + 1013904223) >>> 0;
      return s / 4294967296;
    };
    for (let i = 0; i < this.count; i++) {
      this.basePos[i * 3] = (rand() - 0.5) * 16;
      this.basePos[i * 3 + 1] = rand() * 9;
      this.basePos[i * 3 + 2] = (rand() - 0.5) * 20 - 2;
      this.seeds[i] = rand() * Math.PI * 2;
      pos[i * 3] = this.basePos[i * 3];
      pos[i * 3 + 1] = this.basePos[i * 3 + 1];
      pos[i * 3 + 2] = this.basePos[i * 3 + 2];
    }
    this.geo = new THREE.BufferGeometry();
    this.geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    this.mat = new THREE.PointsMaterial({ color: "#ffffff", size: 0.13, transparent: true, opacity: 0.80, depthWrite: false });
    this.points = new THREE.Points(this.geo, this.mat);
    this.group.add(this.points);
  }

  update(type: WeatherType, tSec: number): void {
    if (type === "none") {
      this.group.visible = false;
      return;
    }
    this.group.visible = true;
    const arr = this.geo.attributes.position.array as Float32Array;

    if (type === "snow") {
      this.mat.color.set("#ffffff");
      this.mat.size = 0.13;
      this.mat.opacity = 0.84;
    } else if (type === "rain") {
      this.mat.color.set("#b3d4f7");
      this.mat.size = 0.085;
      this.mat.opacity = 0.58;
    } else if (type === "ash_embers") {
      this.mat.color.set("#ff844d");
      this.mat.size = 0.10;
      this.mat.opacity = 0.72;
    } else if (type === "fog_wisps") {
      this.mat.color.set("#b8d0f2");
      this.mat.size = 0.22;
      this.mat.opacity = 0.14;
    } else {
      this.mat.color.set("#ffe6be");
      this.mat.size = 0.055;
      this.mat.opacity = 0.28;
    }

    const fallSpeed = type === "rain" ? 11.5 : type === "snow" ? 1.55 : type === "ash_embers" ? -0.9 : 0.16;

    for (let i = 0; i < this.count; i++) {
      const bx = this.basePos[i * 3];
      const by = this.basePos[i * 3 + 1];
      const bz = this.basePos[i * 3 + 2];
      const ph = this.seeds[i];

      let y = (by - tSec * fallSpeed) % 9;
      if (y < 0) y += 9;

      const drift =
        type === "rain"
          ? 0
          : type === "fog_wisps"
            ? Math.sin(tSec * 0.45 + ph) * 1.4
            : Math.sin(tSec * 1.15 + ph) * 0.45;

      arr[i * 3] = bx + drift;
      arr[i * 3 + 1] = y;
      arr[i * 3 + 2] = bz + Math.cos(tSec * 0.7 + ph) * 0.25;
    }
    this.geo.attributes.position.needsUpdate = true;
  }

  dispose(): void {
    this.geo.dispose();
    this.mat.dispose();
  }
}
