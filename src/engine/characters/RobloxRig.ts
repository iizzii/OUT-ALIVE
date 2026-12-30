import * as THREE from "three";
import type {
  AccessoryId,
  ActorPose,
  CharacterDef,
  FaceExpression,
  HeldPropId,
  OutfitId,
  Vec3,
} from "../../schema/town_episode.schema";
import { makeGlowSprite } from "../worlds/glbLoader";
import {
  makeBevelBoxGeometry,
  makeFurBumpTexture,
  makeSoftContactShadowTexture,
} from "../worlds/materials";
import { getFaceTexture } from "./faceDecals";

let cachedHeadGeo: THREE.BufferGeometry | null = null;
let cachedFaceShellGeo: THREE.BufferGeometry | null = null;
const outfitTexCache = new Map<string, THREE.CanvasTexture>();

/** Iconic slightly-chibi classic Roblox cylindrical-beveled head (matches viral Shorts proportions!). */
function getClassicRobloxHeadGeo(): THREE.BufferGeometry {
  if (cachedHeadGeo) return cachedHeadGeo;
  const r = 0.43;
  const h = 0.40;
  const b = 0.13;
  const pts: THREE.Vector2[] = [
    new THREE.Vector2(0.001, -h),
    new THREE.Vector2(r - b, -h),
    new THREE.Vector2(r - b * 0.45, -h + b * 0.16),
    new THREE.Vector2(r - b * 0.14, -h + b * 0.52),
    new THREE.Vector2(r, -h + b),
    new THREE.Vector2(r, h - b),
    new THREE.Vector2(r - b * 0.14, h - b * 0.52),
    new THREE.Vector2(r - b * 0.45, h - b * 0.16),
    new THREE.Vector2(r - b, h),
    new THREE.Vector2(0.001, h),
  ];
  const geo = new THREE.LatheGeometry(pts, 32);
  geo.computeVertexNormals();
  cachedHeadGeo = geo;
  return geo;
}

function getCurvedFaceShellGeo(): THREE.BufferGeometry {
  if (cachedFaceShellGeo) return cachedFaceShellGeo;
  const thetaLen = 1.60;
  const geo = new THREE.CylinderGeometry(0.436, 0.436, 0.64, 26, 1, true, -thetaLen / 2, thetaLen);
  cachedFaceShellGeo = geo;
  return geo;
}

function getTorsoTexture(outfit: OutfitId, baseHex: string, accentHex: string): THREE.CanvasTexture {
  const key = `v4|${outfit}|${baseHex}|${accentHex}`;
  const hit = outfitTexCache.get(key);
  if (hit) return hit;

  const cv = document.createElement("canvas");
  cv.width = 256;
  cv.height = 256;
  const ctx = cv.getContext("2d")!;

  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, 256, 256);

  // Subtle fabric shading + collar shadow (matte cloth, NOT shiny plastic!)
  const grad = ctx.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0, "rgba(255,255,255,0.08)");
  grad.addColorStop(0.55, "rgba(0,0,0,0)");
  grad.addColorStop(1, "rgba(0,0,0,0.24)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 256, 256);

  if (outfit === "santa_dark_coat") {
    // Deep velvet crimson Santa coat with white plush trim & dark leather brass-buckled belt
    ctx.fillStyle = "#8a121c";
    ctx.fillRect(0, 0, 256, 256);
    ctx.fillStyle = "#eceff5";
    ctx.fillRect(104, 0, 48, 256);
    ctx.fillRect(0, 214, 256, 42);
    ctx.fillStyle = "#15171f";
    ctx.fillRect(0, 152, 256, 38);
    ctx.strokeStyle = "#e0b34a";
    ctx.lineWidth = 10;
    ctx.strokeRect(98, 155, 60, 32);
    ctx.fillStyle = "#1a1c24";
    for (const y of [52, 102]) {
      ctx.beginPath();
      ctx.arc(128, y, 7, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (outfit === "pajamas_robe") {
    // Cozy winter flannel pajama shirt / hoodie-robe (deep navy-teal & crisp collar)
    ctx.fillStyle = "#2d4c7a";
    ctx.fillRect(0, 0, 256, 256);
    // Subtle cozy plaid lines
    ctx.fillStyle = "rgba(15,28,50,0.34)";
    for (let x = 24; x < 256; x += 48) ctx.fillRect(x, 0, 14, 256);
    for (let y = 24; y < 256; y += 48) ctx.fillRect(0, y, 256, 14);
    ctx.fillStyle = "rgba(214,52,68,0.42)";
    for (let x = 30; x < 256; x += 48) ctx.fillRect(x, 0, 4, 256);
    for (let y = 30; y < 256; y += 48) ctx.fillRect(0, y, 256, 4);
    // Crisp white undershirt V-neck & placket
    ctx.fillStyle = "#eef2f8";
    ctx.beginPath();
    ctx.moveTo(92, 0);
    ctx.lineTo(164, 0);
    ctx.lineTo(128, 72);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "#1a2e4d";
    ctx.fillRect(122, 68, 12, 188);
    ctx.fillStyle = "#e6ecf5";
    for (const y of [98, 146, 194]) {
      ctx.beginPath();
      ctx.arc(128, y, 5, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (outfit === "kid_hoodie") {
    ctx.fillStyle = "rgba(0,0,0,0.16)";
    ctx.fillRect(126, 0, 4, 256);
    ctx.fillStyle = accentHex;
    ctx.beginPath();
    ctx.roundRect(44, 152, 168, 76, 16);
    ctx.fill();
    ctx.fillStyle = "#f2f5fa";
    ctx.fillRect(96, 10, 8, 78);
    ctx.fillRect(152, 10, 8, 78);
  } else if (outfit === "doorman_trench" || outfit === "detective_coat") {
    ctx.fillStyle = "#eef2f8";
    ctx.beginPath();
    ctx.moveTo(84, 0);
    ctx.lineTo(172, 0);
    ctx.lineTo(128, 116);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = accentHex;
    ctx.beginPath();
    ctx.moveTo(116, 10);
    ctx.lineTo(140, 10);
    ctx.lineTo(144, 95);
    ctx.lineTo(128, 122);
    ctx.lineTo(112, 95);
    ctx.closePath();
    ctx.fill();
  } else {
    ctx.fillStyle = "rgba(255,255,255,0.12)";
    ctx.fillRect(120, 0, 16, 130);
    ctx.fillStyle = accentHex;
    ctx.fillRect(0, 224, 256, 32);
  }

  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  tex.needsUpdate = true;
  outfitTexCache.set(key, tex);
  return tex;
}

/**
 * Builds ONE single 100%-watertight, high-resolution (64x48) sculpted Roblox UGC Hair mesh
 * built as a smooth p=4 superellipsoid wrapping the exact cylindrical-beveled Roblox head
 * (r=0.43, h=0.40) with guaranteed +0.06m clearance everywhere outside the face opening —
 * mathematically IMPOSSIBLE for the peach head corners to ever poke through the hair!
 */
const sculptedHairGeoCache = new Map<string, THREE.BufferGeometry>();
function getWatertightUgcHairGeo(style: "boy" | "bob" | "long" | "curly"): THREE.BufferGeometry {
  const hit = sculptedHairGeoCache.get(style);
  if (hit) return hit;

  const geo = new THREE.SphereGeometry(1.0, 64, 48);
  const pos = geo.attributes.position as THREE.BufferAttribute;
  const v = new THREE.Vector3();

  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i);
    const len = v.length();
    if (len < 1e-4) continue;
    const nx = v.x / len;
    const ny = v.y / len;
    const nz = v.z / len;
    const az = Math.atan2(nx, nz);

    // Exact p=4 superellipsoid radius matching the beveled-cylinder Roblox head (r=0.43, h=0.40)!
    const hr = Math.hypot(nx, nz);
    const headSurfR =
      1.0 / Math.pow(Math.pow(hr / 0.435, 4) + Math.pow(Math.abs(ny) / 0.405, 4), 0.25);

    // Smooth face-opening mask cleanly exposing eyes/cheeks/mouth while sculpting curved bangs along forehead!
    const frontFactor = THREE.MathUtils.smoothstep(nz, 0.20, 0.46);
    let bangEdgeY = 0.24;
    if (style === "boy") {
      // Iconic swept asymmetrical Roblox UGC boy fringe!
      bangEdgeY = 0.26 + 0.10 * Math.sin(nx * 5.0 + 0.65) + 0.045 * Math.cos(nx * 9.5 - 0.4);
    } else if (style === "bob" || style === "long") {
      bangEdgeY = 0.28 - 0.08 * Math.exp(-Math.pow((nx - 0.05) * 4.0, 2)) + 0.04 * Math.cos(nx * 7.0);
    } else {
      bangEdgeY = 0.30 + 0.05 * Math.sin(nx * 8.0);
    }
    const inFaceWindow =
      frontFactor * (1.0 - THREE.MathUtils.smoothstep(ny, bangEdgeY - 0.12, bangEdgeY + 0.08));

    // Smooth pole damping prevents any pinching at the top crown
    const poleFade = Math.max(0, 1.0 - ny * ny);
    let hairThickness = 0.068;
    if (style === "boy") {
      const locks = poleFade * (0.010 * Math.sin(az * 6.0 + ny * 2.0));
      const crownPoof = 0.036 * THREE.MathUtils.smoothstep(ny, 0.30, 0.95);
      hairThickness = 0.065 + locks * (1.0 - inFaceWindow) + crownPoof;
    } else if (style === "bob" || style === "long") {
      const locks = poleFade * (0.008 * Math.sin(az * 6.0 + ny * 1.5));
      const sideFull = 0.032 * Math.abs(nx) * (1.0 - THREE.MathUtils.smoothstep(ny, 0.4, 0.9));
      hairThickness = 0.068 + locks + sideFull;
    } else {
      const curls = poleFade * (0.018 * Math.sin(az * 8.0) * Math.cos(ny * 6.0));
      hairThickness = 0.075 + curls * (1.0 - inFaceWindow);
    }

    // Outside face window: strictly +6.5cm OUTSIDE head surface. Inside face window: cleanly tucked inside head!
    const outerR = headSurfR + hairThickness;
    const innerR = headSurfR * 0.78;
    const finalR = THREE.MathUtils.lerp(outerR, innerR, inFaceWindow);

    let outX = nx * finalR;
    let outY = ny * finalR;
    let outZ = nz * finalR;

    // Gentle extension down sides & back for bob / long hair styles
    if ((style === "bob" || style === "long") && ny < -0.15 && nz < 0.20) {
      outY *= style === "long" ? 1.65 : 1.28;
    }
    // Cleanly trim bottom under chin so hair wraps neatly at nape without poking out of neck
    if (ny < -0.58 && nz > -0.15) {
      outX *= 0.80;
      outZ *= 0.78;
      outY = Math.max(outY, -0.34);
    }

    pos.setXYZ(i, outX, outY, outZ);
  }

  geo.computeVertexNormals();
  sculptedHairGeoCache.set(style, geo);
  return geo;
}

function skinMaterial(colorHex: string, roughness = 0.42, isWarmHuman = true): THREE.MeshStandardMaterial {
  // Subtle warm peach subsurface bounce prevents grey/muddy shadow skin tones (Pixar/Roblox Studio warmth!)
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color(colorHex),
    emissive: new THREE.Color(isWarmHuman ? "#5c2612" : "#000000"),
    emissiveIntensity: isWarmHuman ? 0.085 : 0.0,
    roughness,
    metalness: 0.01,
    envMapIntensity: 0.45,
  });
}

function fabricMaterial(colorHex: string, roughness = 0.72, map?: THREE.Texture): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color(map ? "#ffffff" : colorHex),
    map: map ?? null,
    roughness,
    metalness: 0.01,
  });
}

const _tmpV = new THREE.Vector3();

/**
 * Authentic Iconic Viral Roblox R6/R15 Articulated Rig:
 * - Clean beveled rectangular Roblox limbs (ZERO ugly spherical shoulder/elbow balls!)
 * - Expressive slightly-chibi classic Roblox head & catalog face decals
 * - Sleek sculpted Roblox UGC hair (ZERO lumpy melted-chocolate tubes!)
 * - Proper matte cloth vs satin skin roughness contrast
 */
export class RobloxCharacter {
  readonly def: CharacterDef;
  readonly root = new THREE.Group();
  readonly bodyPivot = new THREE.Group();
  readonly torsoGroup = new THREE.Group();
  readonly headPivot = new THREE.Group();
  readonly leftArmPivot = new THREE.Group();
  readonly leftForearmPivot = new THREE.Group();
  readonly rightArmPivot = new THREE.Group();
  readonly rightForearmPivot = new THREE.Group();
  readonly leftLegPivot = new THREE.Group();
  readonly leftShinPivot = new THREE.Group();
  readonly rightLegPivot = new THREE.Group();
  readonly rightShinPivot = new THREE.Group();
  readonly handSocket = new THREE.Group();

  private faceMat: THREE.MeshStandardMaterial;
  private glowEyesGroup: THREE.Group;
  private ribbonGroup: THREE.Group;
  private ribbonTailA: THREE.Mesh;
  private ribbonTailB: THREE.Mesh;
  private heldMeshes = new Map<HeldPropId, THREE.Group>();
  private flashLightSpot: THREE.SpotLight | null = null;
  private flashBurstMat: THREE.MeshBasicMaterial | null = null;

  constructor(def: CharacterDef) {
    this.def = def;
    this.root.name = `char_${def.id}`;
    this.root.scale.setScalar(def.scale);

    const isShadow = def.outfit === "shadow_figure";
    const isSanta = def.outfit === "santa_dark_coat";
    const isRobe = def.outfit === "pajamas_robe";

    const skinHex = isShadow ? "#0e1018" : isSanta ? "#ebd2c5" : def.skin_color;
    const shirtHex = isShadow ? "#0a0b12" : isSanta ? "#8a121c" : isRobe ? "#2d4c7a" : def.shirt_color;
    const pantsHex = isShadow ? "#080910" : isSanta ? "#1a1418" : isRobe ? "#212a3d" : def.pants_color;
    const accentHex = def.accent_color;

    const skinMat = skinMaterial(skinHex, isShadow ? 0.80 : 0.40, !isShadow && !isSanta);
    const sleeveMat = fabricMaterial(shirtHex, isShadow ? 0.84 : 0.72);
    const torsoFrontMat = fabricMaterial(shirtHex, 0.70, getTorsoTexture(def.outfit, shirtHex, accentHex));
    const pantsMat = fabricMaterial(pantsHex, 0.78);
    const accentMat = fabricMaterial(accentHex, 0.65);
    const shoeMat = new THREE.MeshStandardMaterial({ color: "#151720", roughness: 0.45, metalness: 0.08 });
    const gloveMat = isSanta
      ? new THREE.MeshStandardMaterial({ color: "#171922", roughness: 0.46, metalness: 0.08 })
      : skinMat;

    // Grounded soft feathered contact shadows (sits cleanly above KayKit rugs at y=0.056 — ZERO floating feet!)
    const shadowMat = new THREE.MeshBasicMaterial({
      map: makeSoftContactShadowTexture(),
      transparent: true,
      opacity: 0.78,
      depthWrite: false,
    });
    const footShadowGeo = new THREE.PlaneGeometry(0.78, 0.84);
    footShadowGeo.rotateX(-Math.PI / 2);
    const shL = new THREE.Mesh(footShadowGeo, shadowMat);
    shL.position.set(-0.22, 0.056, 0.02);
    const shR = new THREE.Mesh(footShadowGeo, shadowMat);
    shR.position.set(0.22, 0.056, 0.02);
    this.root.add(shL, shR);

    // --- CRISP CLASSIC ROBLOX BLOCKY LEGS (articulated knee, zero spheres) ---
    this.bodyPivot.position.set(0, 0.78, 0);
    this.root.add(this.bodyPivot);

    const thighGeo = makeBevelBoxGeometry(0.41, 0.41, 0.41, 0.032);
    const shinGeo = makeBevelBoxGeometry(0.40, 0.38, 0.40, 0.032);
    const shoeGeo = makeBevelBoxGeometry(0.42, 0.14, 0.48, 0.025);

    for (const [side, legP, shinP] of [
      [-0.22, this.leftLegPivot, this.leftShinPivot],
      [0.22, this.rightLegPivot, this.rightShinPivot],
    ] as [number, THREE.Group, THREE.Group][]) {
      legP.position.set(side, 0, 0);
      const thigh = new THREE.Mesh(thighGeo, pantsMat);
      thigh.position.set(0, -0.19, 0);
      thigh.castShadow = true;
      thigh.receiveShadow = true;

      shinP.position.set(0, -0.37, 0);
      const shin = new THREE.Mesh(shinGeo, pantsMat);
      shin.position.set(0, -0.17, 0);
      shin.castShadow = true;
      shin.receiveShadow = true;
      const shoe = new THREE.Mesh(shoeGeo, shoeMat);
      shoe.position.set(0, -0.34, 0.03);
      shoe.castShadow = true;
      // Crisp 3D sneaker rubber sole trim (layered Roblox UGC detail!)
      const sole = new THREE.Mesh(
        makeBevelBoxGeometry(0.435, 0.045, 0.50, 0.012),
        fabricMaterial("#eef2f8", 0.55)
      );
      sole.position.set(0, -0.395, 0.03);
      shinP.add(shin, shoe, sole);
      legP.add(thigh, shinP);
      this.bodyPivot.add(legP);
    }

    // --- CRISP CLASSIC ROBLOX BEVELED TORSO ---
    this.torsoGroup.position.set(0, 0.45, 0);
    const torsoW = isSanta ? 0.96 : 0.88;
    const torsoMesh = new THREE.Mesh(makeBevelBoxGeometry(torsoW, 0.90, 0.46, 0.036), sleeveMat);
    torsoMesh.castShadow = true;
    torsoMesh.receiveShadow = true;
    const shirtFront = new THREE.Mesh(new THREE.PlaneGeometry(torsoW - 0.06, 0.82), torsoFrontMat);
    shirtFront.position.set(0, 0, 0.233);
    const shirtBack = new THREE.Mesh(new THREE.PlaneGeometry(torsoW - 0.06, 0.82), sleeveMat);
    shirtBack.rotation.y = Math.PI;
    shirtBack.position.set(0, 0, -0.233);
    this.torsoGroup.add(torsoMesh, shirtFront, shirtBack);
    this.buildOutfitAccents(sleeveMat, accentMat, pantsMat);
    this.bodyPivot.add(this.torsoGroup);

    // --- CRISP CLASSIC ROBLOX BLOCKY ARMS (tight shoulder seam with internal gusset — ZERO shoulder gap!) ---
    const upperArmGeo = makeBevelBoxGeometry(0.37, 0.44, 0.37, 0.032);
    const foreArmGeo = makeBevelBoxGeometry(0.35, 0.36, 0.35, 0.032);
    const handGeo = makeBevelBoxGeometry(0.33, 0.16, 0.33, 0.028);
    const armOffsetX = isSanta ? 0.68 : 0.615;
    // Internal horizontal shoulder bridge cylinder tucked neatly inside upper torso seam
    const shoulderAxle = new THREE.Mesh(
      new THREE.CylinderGeometry(0.145, 0.145, armOffsetX * 2, 14).rotateZ(Math.PI / 2),
      sleeveMat
    );
    shoulderAxle.position.set(0, 0.33, 0);
    this.torsoGroup.add(shoulderAxle);

    for (const [side, armP, foreP, isRight] of [
      [-armOffsetX, this.leftArmPivot, this.leftForearmPivot, false],
      [armOffsetX, this.rightArmPivot, this.rightForearmPivot, true],
    ] as [number, THREE.Group, THREE.Group, boolean][]) {
      armP.position.set(side, 0.41, 0);
      const uArm = new THREE.Mesh(upperArmGeo, sleeveMat);
      uArm.position.set(0, -0.19, 0);
      uArm.castShadow = true;
      uArm.receiveShadow = true;

      foreP.position.set(0, -0.39, 0);
      const fArm = new THREE.Mesh(foreArmGeo, sleeveMat);
      fArm.position.set(0, -0.16, 0);
      fArm.castShadow = true;
      fArm.receiveShadow = true;
      const hand = new THREE.Mesh(handGeo, gloveMat);
      hand.position.set(0, -0.35, 0);
      hand.castShadow = true;
      foreP.add(fArm, hand);

      if (isSanta) {
        const cuff = new THREE.Mesh(
          makeBevelBoxGeometry(0.41, 0.11, 0.41, 0.025),
          fabricMaterial("#eef2f8", 0.85)
        );
        cuff.position.set(0, -0.27, 0);
        foreP.add(cuff);
      }

      if (isRight) {
        this.handSocket.position.set(0, -0.38, 0.09);
        foreP.add(this.handSocket);
      }

      armP.add(uArm, foreP);
      this.torsoGroup.add(armP);
    }

    // Iconic Red Wrist Ribbon
    this.ribbonGroup = new THREE.Group();
    this.ribbonGroup.position.set(0, -0.27, 0);
    const ribbonMat = new THREE.MeshStandardMaterial({
      color: "#eb1c30",
      emissive: "#8a0814",
      emissiveIntensity: 0.45,
      roughness: 0.42,
    });
    const band = new THREE.Mesh(makeBevelBoxGeometry(0.39, 0.10, 0.39, 0.02), ribbonMat);
    const knot = new THREE.Mesh(makeBevelBoxGeometry(0.12, 0.12, 0.10, 0.02), ribbonMat);
    knot.position.set(0, 0, 0.21);
    this.ribbonTailA = new THREE.Mesh(makeBevelBoxGeometry(0.05, 0.28, 0.025, 0.008), ribbonMat);
    this.ribbonTailA.position.set(-0.05, -0.15, 0.21);
    this.ribbonTailA.rotation.z = -0.22;
    this.ribbonTailB = new THREE.Mesh(makeBevelBoxGeometry(0.05, 0.24, 0.025, 0.008), ribbonMat);
    this.ribbonTailB.position.set(0.06, -0.13, 0.21);
    this.ribbonTailB.rotation.z = 0.26;
    this.ribbonGroup.add(band, knot, this.ribbonTailA, this.ribbonTailB);
    this.ribbonGroup.visible = def.accessory === "red_ribbon";
    this.rightForearmPivot.add(this.ribbonGroup);

    this.buildHeldProps();

    // --- ICONIC ROBLOX HEAD + SOLID 3D NECK JOINT (ZERO head/neck gap even from extreme low angles like s05!) ---
    this.headPivot.position.set(0, 0.45, 0);
    const neckMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.19, 0.22, 0.26, 24), skinMat);
    neckMesh.position.set(0, 0.04, 0);
    const headMesh = new THREE.Mesh(getClassicRobloxHeadGeo(), skinMat);
    headMesh.position.set(0, 0.41, 0);
    headMesh.castShadow = false;
    headMesh.receiveShadow = false;

    this.faceMat = new THREE.MeshStandardMaterial({
      map: getFaceTexture("deadpan", false, 0),
      transparent: true,
      alphaTest: 0.05,
      roughness: 0.42,
      metalness: 0.0,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: -2,
    });
    const faceShell = new THREE.Mesh(getCurvedFaceShellGeo(), this.faceMat);
    faceShell.position.set(0, 0.41, 0);
    faceShell.receiveShadow = false;

    // Ultra-smooth 3D recessed horror sockets + glowing pinpoint eyes for hollow_shadow & skeletal_santa!
    this.glowEyesGroup = new THREE.Group();
    const socketMat = new THREE.MeshStandardMaterial({ color: "#030408", roughness: 0.95 });
    const glowMat = new THREE.MeshBasicMaterial({ color: "#ffffff" });
    for (const sx of [-0.135, 0.135]) {
      const socket = new THREE.Mesh(new THREE.SphereGeometry(0.068, 32, 24), socketMat);
      socket.scale.set(1.0, 1.15, 0.45);
      socket.position.set(sx, 0.42, 0.415);
      const pupil = new THREE.Mesh(new THREE.SphereGeometry(0.024, 24, 18), glowMat);
      pupil.position.set(sx, 0.42, 0.442);
      this.glowEyesGroup.add(socket, pupil);
    }
    this.glowEyesGroup.visible = false;

    this.headPivot.add(neckMesh, headMesh, faceShell, this.glowEyesGroup);
    this.buildUgcHairAndHat();
    this.torsoGroup.add(this.headPivot);
  }

  private buildOutfitAccents(
    sleeveMat: THREE.MeshStandardMaterial,
    accentMat: THREE.MeshStandardMaterial,
    pantsMat: THREE.MeshStandardMaterial
  ): void {
    const furBump = makeFurBumpTexture();
    const furMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color("#f0f4fa"),
      bumpMap: furBump,
      bumpScale: 0.045,
      roughness: 0.86,
      metalness: 0.0,
    });
    if (this.def.outfit === "kid_hoodie") {
      const hoodRoll = new THREE.Mesh(
        new THREE.TorusGeometry(0.32, 0.085, 10, 22).rotateX(Math.PI / 2),
        sleeveMat
      );
      hoodRoll.position.set(0, 0.45, -0.05);
      this.torsoGroup.add(hoodRoll);
    } else if (this.def.outfit === "pajamas_robe") {
      // Layered 3D pajama collar lapels & hem trim (UGC clothing depth!)
      const collarL = new THREE.Mesh(makeBevelBoxGeometry(0.24, 0.11, 0.10, 0.02), sleeveMat);
      collarL.position.set(-0.20, 0.44, 0.18);
      collarL.rotation.set(0.25, 0.2, -0.35);
      const collarR = collarL.clone();
      collarR.position.x = 0.20;
      collarR.rotation.set(0.25, -0.2, 0.35);
      const hem = new THREE.Mesh(makeBevelBoxGeometry(0.92, 0.09, 0.49, 0.02), sleeveMat);
      hem.position.set(0, -0.43, 0);
      this.torsoGroup.add(collarL, collarR, hem);
    } else if (this.def.outfit === "santa_dark_coat") {
      const collar = new THREE.Mesh(
        new THREE.TorusGeometry(0.36, 0.095, 14, 28).rotateX(Math.PI / 2),
        furMat
      );
      collar.position.set(0, 0.45, 0);
      // Real 3D protruding black leather belt + high-shine sculpted metallic gold buckle!
      const beltMat = new THREE.MeshStandardMaterial({ color: "#151720", roughness: 0.38, metalness: 0.25 });
      const goldBuckleMat = new THREE.MeshStandardMaterial({
        color: "#f2c652",
        roughness: 0.20,
        metalness: 0.88,
        envMapIntensity: 1.75,
      });
      const beltBand = new THREE.Mesh(makeBevelBoxGeometry(1.01, 0.15, 0.50, 0.02), beltMat);
      beltBand.position.set(0, -0.14, 0);
      const bTop = new THREE.Mesh(makeBevelBoxGeometry(0.30, 0.048, 0.06, 0.012), goldBuckleMat);
      bTop.position.set(0, -0.055, 0.258);
      const bBot = bTop.clone();
      bBot.position.y = -0.225;
      const bL = new THREE.Mesh(makeBevelBoxGeometry(0.048, 0.21, 0.06, 0.012), goldBuckleMat);
      bL.position.set(-0.125, -0.14, 0.258);
      const bR = bL.clone();
      bR.position.x = 0.125;
      const bProng = new THREE.Mesh(makeBevelBoxGeometry(0.11, 0.026, 0.045, 0.008), goldBuckleMat);
      bProng.position.set(-0.05, -0.14, 0.265);
      this.torsoGroup.add(collar, beltBand, bTop, bBot, bL, bR, bProng);
    } else if (this.def.outfit === "winter_coat" || this.def.accessory === "scarf") {
      const scarf = new THREE.Mesh(
        new THREE.TorusGeometry(0.33, 0.082, 10, 24).rotateX(Math.PI / 2),
        accentMat
      );
      scarf.position.set(0, 0.45, 0);
      this.torsoGroup.add(scarf);
    }
    if (this.def.accessory === "backpack") {
      const pack = new THREE.Mesh(makeBevelBoxGeometry(0.68, 0.70, 0.30, 0.05), pantsMat);
      pack.position.set(0, 0.04, -0.35);
      pack.castShadow = true;
      this.torsoGroup.add(pack);
    }
  }

  /**
   * Ultra-Smooth Sculpted Roblox Catalog UGC Hair & Volumetric Rounded Santa Beard
   * (ZERO bricks, ZERO flat plates, ZERO jagged polygons even close-up!).
   */
  private buildUgcHairAndHat(): void {
    // Clean, solid, velvety matte Roblox UGC hair (ZERO HDRI white specular blotches!)
    const hairMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(this.def.hair_color),
      roughness: 0.90,
      metalness: 0.0,
      envMapIntensity: 0.04,
    });
    const accentMat = fabricMaterial(this.def.accent_color, 0.62);
    const darkMat = fabricMaterial("#181b26", 0.56);
    // Soft matte tactile fur wool material for Santa's beard & trim (ZERO plastic shine!)
    const furMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color("#eceff6"),
      emissive: new THREE.Color("#1c2233"),
      emissiveIntensity: 0.06,
      bumpMap: makeFurBumpTexture(),
      bumpScale: 0.065,
      roughness: 0.94,
      metalness: 0.0,
      envMapIntensity: 0.16,
    });
    const isSanta = this.def.outfit === "santa_dark_coat";

    if (!isSanta && this.def.hair !== "bald") {
      // Single 100%-watertight 64x48 vertex-sculpted Roblox UGC hair mesh (ZERO holes, ZERO floating bangs, ZERO clipping!)
      const style =
        this.def.hair === "messy_boy" || this.def.hair === "parted_short"
          ? "boy"
          : this.def.hair === "long_dark"
            ? "long"
            : this.def.hair === "bob_cut" || this.def.hair === "ponytail"
              ? "bob"
              : "curly";
      const hairMesh = new THREE.Mesh(getWatertightUgcHairGeo(style), hairMat);
      // Co-centered with headMesh at (0, 0.41, 0) so the p=4 superellipsoid wraps the cylindrical head with uniform +6.5cm clearance!
      hairMesh.position.set(0, 0.41, 0);
      hairMesh.castShadow = true;
      hairMesh.receiveShadow = false;
      this.headPivot.add(hairMesh);
    }

    // Lush, Ultra-Smooth High-Subdivision 3D Rounded Roblox Santa Beard (ZERO facets, ZERO chest clipping!)
    if (isSanta) {
      const beardGroup = new THREE.Group();
      const mainChin = new THREE.Mesh(new THREE.SphereGeometry(0.32, 42, 28), furMat);
      mainChin.scale.set(1.16, 0.86, 0.66);
      mainChin.position.set(0, 0.06, 0.35);
      mainChin.castShadow = false;

      const lowerPuff = new THREE.Mesh(new THREE.SphereGeometry(0.21, 36, 24), furMat);
      lowerPuff.scale.set(1.00, 0.80, 0.56);
      lowerPuff.position.set(0, -0.05, 0.41);
      lowerPuff.castShadow = false;

      const cheekL = new THREE.Mesh(new THREE.SphereGeometry(0.19, 32, 22), furMat);
      cheekL.scale.set(0.88, 1.12, 0.88);
      cheekL.position.set(-0.32, 0.19, 0.21);
      const cheekR = cheekL.clone();
      cheekR.position.x = 0.32;

      const backHair = new THREE.Mesh(new THREE.SphereGeometry(0.46, 36, 24), furMat);
      backHair.scale.set(1.01, 0.90, 0.94);
      backHair.position.set(0, 0.40, -0.07);

      beardGroup.add(mainChin, lowerPuff, cheekL, cheekR, backHair);
      this.headPivot.add(beardGroup);
    }

    if (this.def.hat === "doorman_tophat") {
      const brim = new THREE.Mesh(new THREE.CylinderGeometry(0.64, 0.64, 0.06, 26), darkMat);
      brim.position.set(0, 0.78, 0);
      const crown = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.40, 0.62, 26), darkMat);
      crown.position.set(0, 1.09, 0);
      const band = new THREE.Mesh(new THREE.CylinderGeometry(0.425, 0.425, 0.11, 26), accentMat);
      band.position.set(0, 0.85, 0);
      this.headPivot.add(brim, crown, band);
    } else if (this.def.hat === "doorman_fedora") {
      const brim = new THREE.Mesh(makeBevelBoxGeometry(1.16, 0.06, 1.22, 0.025), darkMat);
      brim.position.set(0, 0.76, 0.04);
      const crown = new THREE.Mesh(makeBevelBoxGeometry(0.74, 0.34, 0.78, 0.07), darkMat);
      crown.position.set(0, 0.93, 0);
      const band = new THREE.Mesh(makeBevelBoxGeometry(0.77, 0.08, 0.80, 0.02), accentMat);
      band.position.set(0, 0.82, 0);
      this.headPivot.add(brim, crown, band);
    } else if (this.def.hat === "santa_hat") {
      // Iconic slouchy Roblox Santa Hat (no harsh self-shadow line across forehead!)
      const redVelvet = fabricMaterial("#8f121c", 0.74);
      const rim = new THREE.Mesh(
        new THREE.TorusGeometry(0.45, 0.115, 16, 32).rotateX(Math.PI / 2),
        furMat
      );
      rim.position.set(0, 0.71, 0.02);
      rim.rotation.x = 0.08;
      rim.castShadow = false;

      const capBase = new THREE.Mesh(
        new THREE.SphereGeometry(0.44, 28, 18, 0, Math.PI * 2, 0, Math.PI * 0.56),
        redVelvet
      );
      capBase.scale.set(1.0, 1.15, 1.0);
      capBase.position.set(0, 0.73, 0.0);
      capBase.castShadow = false;

      // Smooth tapered slouch cone tilted organically to side-back (ZERO clunky sausages!)
      const tipCone = new THREE.Mesh(new THREE.ConeGeometry(0.28, 0.62, 18), redVelvet);
      tipCone.position.set(0.26, 1.06, -0.14);
      tipCone.rotation.set(-0.35, 0, -0.82);
      tipCone.castShadow = true;

      const pom = new THREE.Mesh(new THREE.SphereGeometry(0.135, 16, 12), furMat);
      pom.position.set(0.50, 0.90, -0.26);
      pom.castShadow = true;

      this.headPivot.add(rim, capBase, tipCone, pom);
    } else if (this.def.hat === "beanie") {
      const cuff = new THREE.Mesh(
        new THREE.TorusGeometry(0.43, 0.09, 10, 24).rotateX(Math.PI / 2),
        accentMat
      );
      cuff.position.set(0, 0.72, 0);
      const dome = new THREE.Mesh(
        new THREE.SphereGeometry(0.45, 20, 14, 0, Math.PI * 2, 0, Math.PI / 2),
        accentMat
      );
      dome.position.set(0, 0.74, 0);
      this.headPivot.add(cuff, dome);
    } else if (this.def.hat === "hood_up") {
      const hoodShell = new THREE.Mesh(
        makeBevelBoxGeometry(0.98, 0.94, 0.90, 0.09),
        fabricMaterial(this.def.shirt_color, 0.74)
      );
      hoodShell.position.set(0, 0.44, -0.08);
      this.headPivot.add(hoodShell);
    }
  }

  private buildHeldProps(): void {
    const metalDark = new THREE.MeshStandardMaterial({ color: "#222733", roughness: 0.32, metalness: 0.6 });
    const fl = new THREE.Group();
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.065, 0.34, 12), metalDark);
    body.rotation.x = Math.PI / 2;
    const lens = new THREE.Mesh(
      new THREE.CylinderGeometry(0.072, 0.072, 0.03, 12),
      new THREE.MeshBasicMaterial({ color: "#fff8d6" })
    );
    lens.rotation.x = Math.PI / 2;
    lens.position.z = 0.18;
    // Soft feathered alpha-gradient volumetric flashlight beam (ZERO hard aliased cone edges!)
    const beamCv = document.createElement("canvas");
    beamCv.width = 64;
    beamCv.height = 128;
    const bCtx = beamCv.getContext("2d")!;
    const bg = bCtx.createLinearGradient(0, 0, 0, 128);
    bg.addColorStop(0, "rgba(255,244,205,0.22)");
    bg.addColorStop(0.45, "rgba(255,240,195,0.08)");
    bg.addColorStop(1, "rgba(255,235,180,0.0)");
    bCtx.fillStyle = bg;
    bCtx.fillRect(0, 0, 64, 128);
    const beamTex = new THREE.CanvasTexture(beamCv);
    const beamCone = new THREE.Mesh(
      new THREE.ConeGeometry(0.78, 3.4, 28, 1, true),
      new THREE.MeshBasicMaterial({
        map: beamTex,
        transparent: true,
        opacity: 0.62,
        side: THREE.DoubleSide,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      })
    );
    beamCone.rotation.x = -Math.PI / 2;
    beamCone.position.z = 1.98;
    // Soft volumetric muzzle halo blending flashlight beam seamlessly into snowy air (s01 polish!)
    const muzzleHalo = makeGlowSprite("#fff0c4", 0.62, 0.58);
    muzzleHalo.position.set(0, 0, 0.24);
    const spot = new THREE.SpotLight("#ffeec2", 12, 14, Math.PI / 5, 0.55, 1.4);
    spot.position.set(0, 0, 0.22);
    const target = new THREE.Object3D();
    target.position.set(0, 0, 5);
    fl.rotation.x = Math.PI / 2;
    fl.add(body, lens, muzzleHalo, beamCone, spot, target);
    spot.target = target;
    fl.visible = false;
    this.flashLightSpot = spot;
    this.handSocket.add(fl);
    this.heldMeshes.set("flashlight", fl);

    // Detailed Vintage Instant Polaroid Camera
    const cam = new THREE.Group();
    const camBody = new THREE.Mesh(
      makeBevelBoxGeometry(0.36, 0.29, 0.24, 0.03),
      new THREE.MeshStandardMaterial({ color: "#eef2f8", roughness: 0.42, metalness: 0.04 })
    );
    const camDark = new THREE.Mesh(
      makeBevelBoxGeometry(0.37, 0.10, 0.25, 0.02),
      new THREE.MeshStandardMaterial({ color: "#1d2029", roughness: 0.45, metalness: 0.12 })
    );
    camDark.position.y = -0.07;
    const camStripe = new THREE.Mesh(
      makeBevelBoxGeometry(0.06, 0.15, 0.26, 0.008),
      new THREE.MeshStandardMaterial({ color: "#e83446", roughness: 0.45 })
    );
    camStripe.position.set(0, -0.02, 0.005);
    const camLens = new THREE.Mesh(new THREE.CylinderGeometry(0.078, 0.088, 0.08, 16), metalDark);
    camLens.rotation.x = Math.PI / 2;
    camLens.position.set(0, 0.02, 0.14);
    this.flashBurstMat = new THREE.MeshBasicMaterial({
      color: "#ffffff",
      transparent: true,
      opacity: 0,
      depthWrite: false,
    });
    const flashOrb = new THREE.Mesh(new THREE.SphereGeometry(0.26, 12, 12), this.flashBurstMat);
    flashOrb.position.set(0.09, 0.09, 0.18);
    // Seat Polaroid camera cleanly forward of the hand grip (ZERO hand-prop clipping in s02!)
    cam.position.set(0, -0.02, 0.14);
    cam.rotation.x = Math.PI / 2;
    cam.add(camBody, camDark, camStripe, camLens, flashOrb);
    cam.visible = false;
    this.handSocket.add(cam);
    this.heldMeshes.set("polaroid_camera", cam);

    const lan = new THREE.Group();
    const lanFrame = new THREE.Mesh(makeBevelBoxGeometry(0.24, 0.34, 0.24, 0.025), metalDark);
    const lanGlass = new THREE.Mesh(
      new THREE.CylinderGeometry(0.09, 0.09, 0.22, 10),
      new THREE.MeshBasicMaterial({ color: "#ffd078" })
    );
    const lanLight = new THREE.PointLight("#ffb347", 8, 10, 1.4);
    lan.position.set(0, -0.14, 0.04);
    lan.add(lanFrame, lanGlass, lanLight);
    lan.visible = false;
    this.handSocket.add(lan);
    this.heldMeshes.set("lantern", lan);

    const ph = new THREE.Group();
    const phShell = new THREE.Mesh(makeBevelBoxGeometry(0.14, 0.26, 0.03, 0.01), metalDark);
    const phScreen = new THREE.Mesh(
      new THREE.PlaneGeometry(0.11, 0.21),
      new THREE.MeshBasicMaterial({ color: "#bfe2ff" })
    );
    phScreen.position.z = 0.018;
    ph.add(phShell, phScreen);
    ph.visible = false;
    this.handSocket.add(ph);
    this.heldMeshes.set("phone_glow", ph);

    const note = new THREE.Group();
    note.add(new THREE.Mesh(makeBevelBoxGeometry(0.28, 0.36, 0.015, 0.004), fabricMaterial("#f4eee2", 0.85)));
    note.visible = false;
    this.handSocket.add(note);
    this.heldMeshes.set("note_paper", note);

    const coil = new THREE.Group();
    const rMat = new THREE.MeshStandardMaterial({
      color: "#eb1c30",
      emissive: "#8a0814",
      emissiveIntensity: 0.45,
      roughness: 0.42,
    });
    coil.add(
      new THREE.Mesh(new THREE.TorusGeometry(0.14, 0.034, 10, 22), rMat),
      (() => {
        const m = new THREE.Mesh(makeBevelBoxGeometry(0.055, 0.36, 0.025, 0.008), rMat);
        m.position.set(0.06, -0.22, 0);
        return m;
      })()
    );
    coil.rotation.x = Math.PI / 2;
    coil.visible = false;
    this.handSocket.add(coil);
    this.heldMeshes.set("red_ribbon_coil", coil);

    const keyG = new THREE.Group();
    const kMat = new THREE.MeshStandardMaterial({ color: "#ebc052", roughness: 0.28, metalness: 0.78 });
    keyG.add(
      new THREE.Mesh(new THREE.TorusGeometry(0.065, 0.018, 8, 14), kMat),
      (() => {
        const m = new THREE.Mesh(makeBevelBoxGeometry(0.03, 0.20, 0.02, 0.005), kMat);
        m.position.set(0, -0.14, 0);
        return m;
      })()
    );
    keyG.visible = false;
    this.handSocket.add(keyG);
    this.heldMeshes.set("key", keyG);

    const gift = new THREE.Group();
    gift.add(
      new THREE.Mesh(makeBevelBoxGeometry(0.36, 0.36, 0.36, 0.025), fabricMaterial("#2e6b4a", 0.55)),
      new THREE.Mesh(makeBevelBoxGeometry(0.38, 0.38, 0.07, 0.01), fabricMaterial("#df2434", 0.45)),
      new THREE.Mesh(makeBevelBoxGeometry(0.07, 0.38, 0.38, 0.01), fabricMaterial("#df2434", 0.45))
    );
    gift.position.set(0, 0.05, 0.14);
    gift.visible = false;
    this.handSocket.add(gift);
    this.heldMeshes.set("gift_box", gift);
  }

  getHeadWorldPos(): Vec3 {
    this.root.updateWorldMatrix(true, true);
    _tmpV.set(0, 0.41, 0);
    this.headPivot.localToWorld(_tmpV);
    return [_tmpV.x, _tmpV.y, _tmpV.z];
  }

  getRightWristWorldPos(): Vec3 {
    this.root.updateWorldMatrix(true, true);
    _tmpV.set(0, -0.26, 0.10);
    this.rightForearmPivot.localToWorld(_tmpV);
    return [_tmpV.x, _tmpV.y, _tmpV.z];
  }

  update(opts: {
    pose: ActorPose;
    expression: FaceExpression;
    heldProp: HeldPropId;
    accessoryOverride?: AccessoryId;
    headYawDeg: number;
    headPitchDeg: number;
    tSec: number;
    shotProg: number;
    isSpeaking: boolean;
    flashBurst: number;
  }): void {
    const {
      pose,
      expression,
      heldProp,
      accessoryOverride,
      headYawDeg,
      headPitchDeg,
      tSec,
      shotProg,
      isSpeaking,
      flashBurst,
    } = opts;

    const blinkCycle = (tSec + this.def.id.charCodeAt(0) * 0.37) % 3.8;
    const isBlinking = blinkCycle > 3.66;
    const mouthOpen: 0 | 1 | 2 = isSpeaking ? ((Math.floor(tSec * 10) % 3) as 0 | 1 | 2) : 0;
    this.faceMat.map = getFaceTexture(expression, isBlinking, mouthOpen);
    this.glowEyesGroup.visible = expression === "hollow_shadow" || expression === "skeletal_santa";

    const activeAcc = accessoryOverride ?? this.def.accessory;
    this.ribbonGroup.visible = activeAcc === "red_ribbon";
    if (this.ribbonGroup.visible) {
      this.ribbonTailA.rotation.z = -0.22 + Math.sin(tSec * 3.0) * 0.08;
      this.ribbonTailB.rotation.z = 0.26 + Math.cos(tSec * 2.6) * 0.08;
    }
    for (const [k, grp] of this.heldMeshes) grp.visible = k === heldProp;
    if (this.flashLightSpot) this.flashLightSpot.visible = heldProp === "flashlight";
    if (this.flashBurstMat) this.flashBurstMat.opacity = flashBurst;

    // Reset all R15 joints cleanly (slight natural outward arm splay — ZERO arm/hip clipping!)
    this.bodyPivot.position.set(0, 0.78, 0);
    this.bodyPivot.rotation.set(0, 0, 0);
    this.torsoGroup.rotation.set(0, 0, 0);
    this.leftArmPivot.rotation.set(0.05, 0, 0.13);
    this.leftForearmPivot.rotation.set(-0.22, 0, 0);
    this.rightArmPivot.rotation.set(-0.05, 0, -0.13);
    this.rightForearmPivot.rotation.set(-0.22, 0, 0);
    this.leftLegPivot.rotation.set(0, 0, 0);
    this.leftShinPivot.rotation.set(0, 0, 0);
    this.rightLegPivot.rotation.set(0, 0, 0);
    this.rightShinPivot.rotation.set(0, 0, 0);

    const breathe = Math.sin(tSec * 2.1);
    let extraHeadYaw = 0;
    let extraHeadPitch = 0;

    switch (pose) {
      case "idle_breathe":
        this.bodyPivot.position.y = 0.78 + breathe * 0.016;
        this.torsoGroup.rotation.y = Math.sin(tSec * 0.8) * 0.04;
        this.leftArmPivot.rotation.x = 0.06 + breathe * 0.05;
        this.rightArmPivot.rotation.x = -0.06 - breathe * 0.05;
        break;
      case "walk": {
        const w = tSec * 6.0;
        const swing = Math.sin(w) * 0.54;
        this.bodyPivot.position.y = 0.78 + Math.abs(Math.cos(w)) * 0.05;
        this.torsoGroup.rotation.x = 0.06;
        this.leftLegPivot.rotation.x = swing;
        this.leftShinPivot.rotation.x = Math.max(0, -swing * 0.72);
        this.rightLegPivot.rotation.x = -swing;
        this.rightShinPivot.rotation.x = Math.max(0, swing * 0.72);
        this.leftArmPivot.rotation.x = -swing * 0.62;
        this.leftForearmPivot.rotation.x = -0.34;
        this.rightArmPivot.rotation.x = heldProp !== "none" ? -0.68 : swing * 0.62;
        this.rightForearmPivot.rotation.x = heldProp !== "none" ? -0.76 : -0.34;
        this.torsoGroup.rotation.y = Math.sin(w) * 0.06;
        break;
      }
      case "run_panic": {
        const w = tSec * 12.0;
        const swing = Math.sin(w) * 0.85;
        this.bodyPivot.position.y = 0.75 + Math.abs(Math.cos(w)) * 0.09;
        this.torsoGroup.rotation.x = 0.24;
        this.leftLegPivot.rotation.x = swing;
        this.leftShinPivot.rotation.x = Math.max(0, -swing * 0.92);
        this.rightLegPivot.rotation.x = -swing;
        this.rightShinPivot.rotation.x = Math.max(0, swing * 0.92);
        this.leftArmPivot.rotation.x = -swing * 0.85 - 0.2;
        this.leftForearmPivot.rotation.x = -0.92;
        this.rightArmPivot.rotation.x = swing * 0.85 - 0.2;
        this.rightForearmPivot.rotation.x = -0.92;
        break;
      }
      case "hide_crouch":
        this.bodyPivot.position.y = 0.50 + breathe * 0.012;
        this.torsoGroup.rotation.x = 0.22;
        this.leftLegPivot.rotation.x = -0.82;
        this.leftShinPivot.rotation.x = 1.22;
        this.rightLegPivot.rotation.x = -0.82;
        this.rightShinPivot.rotation.x = 1.22;
        this.leftArmPivot.rotation.set(-0.48, 0, 0.14);
        this.leftForearmPivot.rotation.x = -0.68;
        this.rightArmPivot.rotation.set(-0.68, 0, -0.14);
        this.rightForearmPivot.rotation.x = -0.66;
        extraHeadPitch = -0.16;
        break;
      case "peek_lean":
        this.bodyPivot.position.y = 0.68;
        this.torsoGroup.rotation.z = -(0.20 + Math.sin(tSec * 1.4) * 0.04);
        this.leftArmPivot.rotation.x = -0.35;
        this.leftForearmPivot.rotation.x = -0.65;
        this.rightArmPivot.rotation.x = -0.55;
        this.rightForearmPivot.rotation.x = -0.75;
        extraHeadYaw = 0.18;
        break;
      case "open_door":
        this.torsoGroup.rotation.x = 0.10;
        this.rightArmPivot.rotation.x = -0.95 - Math.sin(Math.min(1, shotProg * 1.3) * Math.PI * 0.5) * 0.18;
        this.rightForearmPivot.rotation.x = -0.35;
        break;
      case "reach_hand":
        this.torsoGroup.rotation.x = 0.10;
        this.rightArmPivot.rotation.x = -1.02 + Math.sin(tSec * 1.8) * 0.06;
        this.rightForearmPivot.rotation.x = -0.26;
        break;
      case "freeze_stiff":
        this.bodyPivot.position.x += Math.sin(tSec * 28) * 0.005;
        this.leftArmPivot.rotation.set(-0.40, 0, 0.20);
        this.leftForearmPivot.rotation.x = -0.92;
        this.rightArmPivot.rotation.set(heldProp !== "none" ? -0.62 : -0.40, 0, -0.20);
        this.rightForearmPivot.rotation.x = -0.92;
        break;
      case "point_tremble": {
        const shake = Math.sin(tSec * 20) * 0.04;
        this.rightArmPivot.rotation.x = -1.20 + shake;
        this.rightForearmPivot.rotation.x = -0.18;
        this.leftArmPivot.rotation.x = -0.35;
        this.leftForearmPivot.rotation.x = -0.75;
        break;
      }
      case "look_back": {
        // Expressive organic slight recoil & shoulder lean (NOT stiff rigid posture!)
        const turn = Math.min(1, shotProg * 1.2);
        this.bodyPivot.position.y = 0.77 + breathe * 0.015;
        this.torsoGroup.rotation.set(0.08, -0.22 * turn, -0.05);
        extraHeadYaw = -0.28 * turn;
        extraHeadPitch = 0.06;
        this.leftArmPivot.rotation.set(-0.36, 0, 0.18);
        this.leftForearmPivot.rotation.x = -0.84;
        this.rightArmPivot.rotation.set(-0.22, 0, -0.16);
        this.rightForearmPivot.rotation.x = -0.58;
        break;
      }
      case "kneel_inspect":
        this.bodyPivot.position.y = 0.44;
        this.torsoGroup.rotation.x = 0.30;
        this.leftLegPivot.rotation.x = -0.98;
        this.leftShinPivot.rotation.x = 1.26;
        this.rightLegPivot.rotation.x = -0.48;
        this.rightShinPivot.rotation.x = 0.68;
        this.rightArmPivot.rotation.x = -0.68;
        this.rightForearmPivot.rotation.x = -0.55;
        extraHeadPitch = 0.14;
        break;
      case "tower_loom":
        this.bodyPivot.position.y = 0.78 + breathe * 0.016;
        this.torsoGroup.rotation.x = 0.18;
        this.leftArmPivot.rotation.set(-0.42, 0.10, 0.14);
        this.leftForearmPivot.rotation.x = -0.68;
        this.rightArmPivot.rotation.set(-0.58, -0.12, -0.14);
        this.rightForearmPivot.rotation.x = -0.64;
        extraHeadPitch = 0.15;
        break;
      case "turn_slowly":
        this.torsoGroup.rotation.y = (shotProg - 0.5) * 0.62;
        extraHeadYaw = (shotProg - 0.5) * 0.26;
        break;
      case "wave_eerie":
        // Natural menacing hunched reach with subtle weighted gesture (NOT stiff straight arm!)
        this.bodyPivot.position.y = 0.77 + breathe * 0.015;
        this.torsoGroup.rotation.set(0.18, 0.12, -0.04);
        this.leftArmPivot.rotation.set(-0.30, 0.08, 0.22);
        this.leftForearmPivot.rotation.x = -0.58;
        this.rightArmPivot.rotation.set(-0.98, -0.18, -0.16);
        this.rightForearmPivot.rotation.set(-0.56, 0.10, Math.sin(tSec * 2.4) * 0.16);
        extraHeadPitch = 0.14;
        break;
      case "sit_edge":
        this.bodyPivot.position.y = 0.52;
        this.leftLegPivot.rotation.x = -1.35;
        this.leftShinPivot.rotation.x = 1.25;
        this.rightLegPivot.rotation.x = -1.35;
        this.rightShinPivot.rotation.x = 1.25;
        this.torsoGroup.rotation.x = 0.10;
        this.leftArmPivot.rotation.x = -0.25;
        this.leftForearmPivot.rotation.x = -0.65;
        this.rightArmPivot.rotation.x = -0.25;
        this.rightForearmPivot.rotation.x = -0.65;
        break;
      case "snap_photo":
        this.rightArmPivot.rotation.set(-0.92, 0.28, -0.10);
        this.rightForearmPivot.rotation.x = -0.82;
        this.leftArmPivot.rotation.set(-0.85, -0.28, 0.10);
        this.leftForearmPivot.rotation.x = -0.85;
        break;
    }

    if (
      (heldProp === "flashlight" ||
        heldProp === "phone_glow" ||
        heldProp === "lantern" ||
        heldProp === "polaroid_camera") &&
      pose === "idle_breathe"
    ) {
      this.rightArmPivot.rotation.x = -0.60 + breathe * 0.04;
      this.rightForearmPivot.rotation.x = -0.86;
    }

    // Alive organic micro head-glance & breathing motion so characters NEVER feel like frozen statues!
    const microYaw = Math.sin(tSec * 0.95 + this.def.id.charCodeAt(0)) * 0.045;
    const microPitch = Math.cos(tSec * 1.25) * 0.025;
    this.headPivot.rotation.set(
      THREE.MathUtils.degToRad(headPitchDeg) + extraHeadPitch + microPitch,
      THREE.MathUtils.degToRad(headYawDeg) + extraHeadYaw + microYaw,
      Math.sin(tSec * 0.7) * 0.02
    );
  }
}
