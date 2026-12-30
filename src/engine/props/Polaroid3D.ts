import * as THREE from "three";
import { RobloxCharacter } from "../characters/RobloxRig";
import { makeBevelBoxGeometry, makeDoorPanelTexture, makeWallpaperTexture } from "../worlds/materials";

export interface BakedPolaroidTextures {
  toddlerPhoto: THREE.Texture;
  necklacePhoto: THREE.Texture;
}

/**
 * Renders genuine 3D Roblox in-engine Polaroid photographs onto 512x512 WebGLRenderTargets
 * using our ACTUAL 3D RobloxCharacter rigs, real 3D nursery doorway, and a real 3D extruded gold
 * "MILLER" heart locket — 100% authentic 3D photography matching the episode's exact world!
 */
export function bakePolaroidPhotos(
  gl: THREE.WebGLRenderer,
  envMap?: THREE.Texture | null
): BakedPolaroidTextures {
  const prevTarget = gl.getRenderTarget();
  const prevExposure = gl.toneMappingExposure;
  const prevClearColor = new THREE.Color();
  gl.getClearColor(prevClearColor);
  const prevClearAlpha = gl.getClearAlpha();

  gl.toneMappingExposure = 1.05;

  const toddlerPhoto = renderToddlerNurseryPhoto(gl, envMap ?? null);
  const necklacePhoto = renderGoldLocketPhoto(gl, envMap ?? null);

  gl.setRenderTarget(prevTarget);
  gl.toneMappingExposure = prevExposure;
  gl.setClearColor(prevClearColor, prevClearAlpha);

  return { toddlerPhoto, necklacePhoto };
}

/** Builds REAL 3D extruded beveled geometric block letters (e.g. "MILLER") directly on the 3D gold heart! */
function build3DExtrudedWord(word: string, mat: THREE.Material): THREE.Group {
  const grp = new THREE.Group();
  const BAR = 0.022;
  const H = 0.135;
  const W = 0.088;
  const DEPTH = 0.020;

  const box = (w: number, h: number, x: number, y: number, rotZ = 0) => {
    const m = new THREE.Mesh(makeBevelBoxGeometry(w, h, DEPTH, 0.005), mat);
    m.position.set(x, y, 0);
    m.rotation.z = rotZ;
    return m;
  };

  const letters = word.toUpperCase().split("");
  const pitch = 0.102;
  const startX = -((letters.length - 1) * pitch) / 2;

  letters.forEach((ch, idx) => {
    const lg = new THREE.Group();
    lg.position.x = startX + idx * pitch;
    if (ch === "M") {
      lg.add(
        box(BAR, H, -W * 0.44, 0),
        box(BAR, H, W * 0.44, 0),
        box(BAR, H * 0.62, -W * 0.18, H * 0.15, 0.44),
        box(BAR, H * 0.62, W * 0.18, H * 0.15, -0.44)
      );
    } else if (ch === "I") {
      lg.add(box(BAR, H, 0, 0), box(W * 0.62, BAR * 0.85, 0, H * 0.45), box(W * 0.62, BAR * 0.85, 0, -H * 0.45));
    } else if (ch === "L") {
      lg.add(box(BAR, H, -W * 0.30, 0), box(W * 0.72, BAR, 0.004, -H * 0.44));
    } else if (ch === "E") {
      lg.add(
        box(BAR, H, -W * 0.34, 0),
        box(W * 0.76, BAR, 0.002, H * 0.44),
        box(W * 0.62, BAR * 0.9, -0.004, 0),
        box(W * 0.76, BAR, 0.002, -H * 0.44)
      );
    } else if (ch === "R") {
      lg.add(
        box(BAR, H, -W * 0.34, 0),
        box(W * 0.68, BAR, -0.002, H * 0.44),
        box(W * 0.68, BAR, -0.002, 0.02),
        box(BAR, H * 0.46, W * 0.32, H * 0.23),
        box(BAR, H * 0.56, W * 0.14, -H * 0.22, 0.48)
      );
    } else {
      lg.add(box(W * 0.6, H, 0, 0));
    }
    grp.add(lg);
  });

  // Ornate 3D beveled gold divider bars above & below the engraved name!
  const ruleTop = new THREE.Mesh(makeBevelBoxGeometry(0.54, 0.012, 0.014, 0.003), mat);
  ruleTop.position.set(0, 0.102, 0);
  const ruleBot = new THREE.Mesh(makeBevelBoxGeometry(0.44, 0.012, 0.014, 0.003), mat);
  ruleBot.position.set(0, -0.102, 0);
  grp.add(ruleTop, ruleBot);

  return grp;
}

function makeEngravedHeartLocketMesh(labelText = "MILLER"): THREE.Group {
  const g = new THREE.Group();

  const s = new THREE.Shape();
  s.moveTo(0, -0.44);
  s.bezierCurveTo(-0.56, -0.05, -0.58, 0.38, -0.24, 0.44);
  s.bezierCurveTo(-0.08, 0.46, 0, 0.32, 0, 0.24);
  s.bezierCurveTo(0, 0.32, 0.08, 0.46, 0.24, 0.44);
  s.bezierCurveTo(0.58, 0.38, 0.56, -0.05, 0, -0.44);

  const heartGeo = new THREE.ExtrudeGeometry(s, {
    depth: 0.10,
    curveSegments: 36,
    bevelEnabled: true,
    bevelSegments: 6,
    steps: 1,
    bevelSize: 0.045,
    bevelThickness: 0.045,
  });
  heartGeo.center();
  heartGeo.computeVertexNormals();

  const goldMat = new THREE.MeshStandardMaterial({
    color: "#edb940",
    emissive: "#241502",
    emissiveIntensity: 0.06,
    metalness: 0.90,
    roughness: 0.22,
    envMapIntensity: 1.75,
  });
  // Darker brushed antique-gold recessed tray + gleaming raised polished 3D gold letters catching specular raking light!
  const trayMat = new THREE.MeshStandardMaterial({
    color: "#7a4f0a",
    emissive: "#1a0e01",
    emissiveIntensity: 0.08,
    metalness: 0.86,
    roughness: 0.46,
    envMapIntensity: 1.25,
  });
  const raisedGoldLetterMat = new THREE.MeshStandardMaterial({
    color: "#ffe078",
    emissive: "#4d3206",
    emissiveIntensity: 0.14,
    metalness: 0.95,
    roughness: 0.14,
    envMapIntensity: 2.2,
  });
  const heartMesh = new THREE.Mesh(heartGeo, goldMat);
  g.add(heartMesh);

  // Smooth bail ring at top of heart
  const bail = new THREE.Mesh(new THREE.TorusGeometry(0.095, 0.024, 18, 36), goldMat);
  bail.position.set(0, 0.45, 0);
  g.add(bail);

  // Cleanly interlocked cinema-round 3D gold chain links arcing up both sides
  for (const side of [-1, 1]) {
    let prevX = side * 0.06;
    let prevY = 0.52;
    for (let i = 0; i < 11; i++) {
      const t = (i + 1) / 11;
      const nx = side * (0.09 + t * 0.72);
      const ny = 0.54 + Math.pow(t, 1.25) * 1.18;
      const dx = nx - prevX;
      const dy = ny - prevY;
      const ang = Math.atan2(dy, dx) - Math.PI / 2;
      const link = new THREE.Mesh(new THREE.TorusGeometry(0.056, 0.015, 20, 36), goldMat);
      link.position.set((prevX + nx) * 0.5, (prevY + ny) * 0.5, -0.01);
      link.rotation.z = ang;
      link.rotation.y = i % 2 === 0 ? 0.15 : Math.PI / 2;
      g.add(link);
      prevX = nx;
      prevY = ny;
    }
  }

  // Sculpted 3D recessed antique-gold medallion tray + outer bezel + gleaming 3D embossed gold "MILLER" letters!
  const trayGeo = new THREE.CircleGeometry(0.315, 48);
  trayGeo.scale(1.16, 0.58, 1);
  const trayMesh = new THREE.Mesh(trayGeo, trayMat);
  trayMesh.position.set(0, 0.04, 0.096);
  const bezelRim = new THREE.Mesh(new THREE.TorusGeometry(0.32, 0.018, 16, 48), goldMat);
  bezelRim.scale.set(1.16, 0.58, 0.72);
  bezelRim.position.set(0, 0.04, 0.098);
  const letters3D = build3DExtrudedWord(labelText, raisedGoldLetterMat);
  letters3D.position.set(0, 0.04, 0.108);
  g.add(trayMesh, bezelRim, letters3D);

  return g;
}

/** PHOTO 1: Actual 3D render of tall horror Santa carrying crying Roblox toddler out of ajar nursery doorway! */
function renderToddlerNurseryPhoto(
  gl: THREE.WebGLRenderer,
  envMap: THREE.Texture | null
): THREE.Texture {
  const miniScene = new THREE.Scene();
  miniScene.background = new THREE.Color("#0d1324");
  miniScene.fog = new THREE.FogExp2("#0d1324", 0.055);
  if (envMap) {
    miniScene.environment = envMap;
    miniScene.environmentIntensity = 0.22;
  }

  const cam = new THREE.PerspectiveCamera(42, 1.0, 0.1, 40);
  cam.position.set(0.15, 1.72, 4.35);
  cam.lookAt(0.08, 1.55, 0.0);

  // Clean controlled Polaroid flash (ZERO overblown pink toddler glow; rich textures preserved!)
  miniScene.add(new THREE.HemisphereLight("#6e94d4", "#1b1628", 0.50));
  const flashLight = new THREE.SpotLight("#e8f0ff", 10.2, 14, Math.PI / 2.8, 0.78, 1.35);
  flashLight.position.set(0.3, 2.2, 4.5);
  flashLight.target.position.set(0, 1.5, 0);
  miniScene.add(flashLight, flashLight.target);

  const nurseryGlow = new THREE.PointLight("#ffbe78", 5.5, 8, 1.5);
  nurseryGlow.position.set(-1.0, 2.2, -1.8);
  // 3/4 sculptural key + subtle cool rim so toddler matches Santa's exact 3D depth & shading in s09!
  const toddlerKey = new THREE.DirectionalLight("#ffe8cc", 1.85);
  toddlerKey.position.set(1.8, 2.6, 1.6);
  const toddlerRim = new THREE.PointLight("#7cb6ff", 4.2, 4.5, 1.5);
  toddlerRim.position.set(1.2, 1.8, -0.8);
  miniScene.add(nurseryGlow, toddlerKey, toddlerRim);

  // Hallway & ajar nursery doorway
  const wallMat = new THREE.MeshStandardMaterial({
    map: makeWallpaperTexture("#38425c", "#2d354d", 4, 2),
    roughness: 0.85,
  });
  const wallL = new THREE.Mesh(makeBevelBoxGeometry(3.5, 4.5, 0.3, 0.02), wallMat);
  wallL.position.set(-3.0, 2.25, -1.2);
  const wallR = new THREE.Mesh(makeBevelBoxGeometry(4.5, 4.5, 0.3, 0.02), wallMat);
  wallR.position.set(2.4, 2.25, -1.2);
  const wallTop = new THREE.Mesh(makeBevelBoxGeometry(2.2, 1.4, 0.3, 0.02), wallMat);
  wallTop.position.set(-0.6, 3.85, -1.2);
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(10, 10),
    new THREE.MeshStandardMaterial({ color: "#523a29", roughness: 0.65 })
  );
  floor.rotation.x = -Math.PI / 2;

  // Open nursery door leaf + pastel crib rail silhouette visible inside nursery
  const doorMat = new THREE.MeshStandardMaterial({
    map: makeDoorPanelTexture("#5a3b2c", "#3e271c"),
    roughness: 0.68,
  });
  const door = new THREE.Mesh(makeBevelBoxGeometry(1.5, 3.1, 0.12, 0.02), doorMat);
  door.position.set(-1.55, 1.55, -0.55);
  door.rotation.y = 0.85;

  const nurseryWall = new THREE.Mesh(
    new THREE.PlaneGeometry(3.2, 3.6),
    new THREE.MeshStandardMaterial({ color: "#3d3354", roughness: 0.85 })
  );
  nurseryWall.position.set(-0.6, 1.8, -2.8);
  miniScene.add(wallL, wallR, wallTop, floor, door, nurseryWall);

  // Real 3D Roblox Santa carrying real 3D crying Roblox toddler!
  const santa = new RobloxCharacter({
    id: "photo_santa",
    name: "Santa",
    role: "entity",
    skin_color: "#e6d0c4",
    shirt_color: "#8a121c",
    pants_color: "#1a1418",
    accent_color: "#ff0000",
    hair_color: "#ffffff",
    outfit: "santa_dark_coat",
    hair: "bald",
    hat: "santa_hat",
    accessory: "none",
    scale: 1.24,
  });
  santa.root.position.set(-0.32, 0, -0.15);
  santa.root.rotation.y = 0.24;
  santa.update({
    pose: "tower_loom",
    expression: "unsettling_santa",
    heldProp: "none",
    headYawDeg: -10,
    headPitchDeg: 6,
    tSec: 1.2,
    shotProg: 0.5,
    isSpeaking: false,
    flashBurst: 0,
  });
  // Seat toddler firmly cradled on Santa's bent left arm (physically carried — ZERO floating in mid-air!)
  santa.leftArmPivot.rotation.set(-0.92, -0.10, 0.12);
  santa.leftForearmPivot.rotation.set(-0.68, 0.35, 0);

  const toddler = new RobloxCharacter({
    id: "photo_toddler",
    name: "Sister",
    role: "kid",
    skin_color: "#f2c39e",
    shirt_color: "#c95b7d",
    pants_color: "#d99db1",
    accent_color: "#e6b445",
    hair_color: "#4a2c1d",
    outfit: "kid_hoodie",
    hair: "bob_cut",
    hat: "none",
    accessory: "none",
    scale: 0.52,
  });
  // Seated directly atop Santa's supporting forearm with legs naturally bent!
  toddler.root.position.set(0.38, 0.86, 0.32);
  toddler.root.rotation.y = -0.14;
  toddler.update({
    pose: "sit_edge",
    expression: "crying",
    heldProp: "none",
    headYawDeg: 8,
    headPitchDeg: 4,
    tSec: 1.2,
    shotProg: 0.5,
    isSpeaking: false,
    flashBurst: 0,
  });
  toddler.leftArmPivot.rotation.set(-0.45, 0, 0.22);
  toddler.rightArmPivot.rotation.set(-0.45, 0, -0.22);
  // Hide ground foot shadow discs on the carried toddler!
  toddler.root.children.forEach((ch) => {
    if (ch instanceof THREE.Mesh) ch.visible = false;
  });

  // Clean gleaming miniature gold locket on toddler's collar
  const miniLocket = makeEngravedHeartLocketMesh("MILLER");
  miniLocket.scale.setScalar(0.16);
  miniLocket.position.set(0.36, 1.38, 0.48);

  miniScene.add(santa.root, toddler.root, miniLocket);

  const rt = new THREE.WebGLRenderTarget(512, 512, {
    minFilter: THREE.LinearFilter,
    magFilter: THREE.LinearFilter,
    format: THREE.RGBAFormat,
  });
  gl.setRenderTarget(rt);
  gl.setClearColor("#0d1324", 1);
  gl.clear();
  gl.render(miniScene, cam);

  return rt.texture;
}

/** PHOTO 2: Dramatic zoomed-in 3D Polaroid Macro with REAL HDR Metallic Reflections on the engraved "MILLER" gold heart locket! */
function renderGoldLocketPhoto(
  gl: THREE.WebGLRenderer,
  envMap: THREE.Texture | null
): THREE.Texture {
  const miniScene = new THREE.Scene();
  miniScene.background = new THREE.Color("#2b1c2a");
  if (envMap) {
    miniScene.environment = envMap;
    miniScene.environmentIntensity = 0.85;
  }

  const cam = new THREE.PerspectiveCamera(34, 1.0, 0.1, 20);
  cam.position.set(0, 0.08, 2.15);
  cam.lookAt(0, 0.02, 0);

  miniScene.add(new THREE.HemisphereLight("#ffe4be", "#241526", 0.62));
  const key = new THREE.DirectionalLight("#fff2d6", 1.85);
  key.position.set(2.8, 2.8, 2.8);
  const glintSpot = new THREE.PointLight("#fff8e0", 4.5, 6, 1.5);
  glintSpot.position.set(1.3, 1.3, 2.0);
  const rim = new THREE.PointLight("#ffd060", 4.2, 8, 1.5);
  rim.position.set(-1.6, -0.7, 1.8);
  miniScene.add(key, glintSpot, rim);

  // Softly lit background collar of the toddler's pink knitted pajamas
  const clothBack = new THREE.Mesh(
    new THREE.PlaneGeometry(4.5, 4.5),
    new THREE.MeshStandardMaterial({ color: "#b55674", roughness: 0.85 })
  );
  clothBack.position.set(0, 0, -0.35);
  const collarTrim = new THREE.Mesh(
    new THREE.TorusGeometry(0.95, 0.12, 12, 32, Math.PI),
    new THREE.MeshStandardMaterial({ color: "#f5e9ee", roughness: 0.82 })
  );
  collarTrim.rotation.z = Math.PI;
  collarTrim.position.set(0, 1.02, -0.25);
  miniScene.add(clothBack, collarTrim);

  // Hero 3D Gold Engraved "MILLER" Heart Locket filling the center of the macro Polaroid!
  const locket = makeEngravedHeartLocketMesh("MILLER");
  locket.scale.setScalar(1.02);
  locket.position.set(0, -0.02, 0.0);
  locket.rotation.set(-0.08, 0.10, -0.04);
  miniScene.add(locket);

  const rt = new THREE.WebGLRenderTarget(512, 512, {
    minFilter: THREE.LinearFilter,
    magFilter: THREE.LinearFilter,
    format: THREE.RGBAFormat,
  });
  gl.setRenderTarget(rt);
  gl.setClearColor("#2b1c2a", 1);
  gl.clear();
  gl.render(miniScene, cam);

  return rt.texture;
}

/** Builds a realistic thick 3D instant Polaroid print frame hosting a live 3D-rendered WebGLRenderTarget photo! */
export function build3DPolaroidCard(opts: {
  photoTex: THREE.Texture;
  timestamp: string;
  width?: number;
  withBackCard?: boolean;
}): THREE.Group {
  const w = opts.width ?? 0.92;
  const h = w * 1.18;
  const group = new THREE.Group();

  // Authentic matte off-white vintage Polaroid card stock (non-blooming tone — ZERO white glow-blob!)
  const paperMat = new THREE.MeshStandardMaterial({
    color: "#dcd5c8",
    roughness: 0.85,
    metalness: 0.0,
  });
  const card = new THREE.Mesh(makeBevelBoxGeometry(w, h, 0.022, 0.005), paperMat);
  card.castShadow = true;
  card.receiveShadow = true;
  group.add(card);

  // Crisp photographic print recessed cleanly on front of Polaroid card (zero bloom washout!)
  const imgW = w * 0.86;
  const imgH = imgW;
  const photoMat = new THREE.MeshStandardMaterial({
    map: opts.photoTex,
    emissiveMap: opts.photoTex,
    emissive: new THREE.Color("#ffffff"),
    emissiveIntensity: 0.06,
    roughness: 0.42,
    metalness: 0.02,
  });
  const photoPlane = new THREE.Mesh(new THREE.PlaneGeometry(imgW, imgH), photoMat);
  photoPlane.position.set(0, h * 0.075, 0.013);
  group.add(photoPlane);

  // Subtle recessed dark bezel shadow framing the photo
  const bezel = new THREE.Mesh(
    new THREE.PlaneGeometry(imgW + 0.018, imgH + 0.018),
    new THREE.MeshBasicMaterial({ color: "#1c1a18" })
  );
  bezel.position.set(0, h * 0.075, 0.012);
  group.add(bezel);

  if (opts.timestamp) {
    // Crisp high-contrast vintage instant film ink stamp (clearly legible on mobile screens!)
    const lblCv = document.createElement("canvas");
    lblCv.width = 512;
    lblCv.height = 96;
    const ctx = lblCv.getContext("2d")!;
    ctx.clearRect(0, 0, 512, 96);
    ctx.fillStyle = "rgba(26, 22, 19, 0.92)";
    ctx.font = "700 30px 'Courier New', monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(opts.timestamp, 256, 52);
    const lblTex = new THREE.CanvasTexture(lblCv);
    lblTex.colorSpace = THREE.SRGBColorSpace;
    const lblPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(imgW, h * 0.16),
      new THREE.MeshBasicMaterial({ map: lblTex, transparent: true, depthWrite: false })
    );
    lblPlane.position.set(0, -h * 0.40, 0.014);
    group.add(lblPlane);
  }

  if (opts.withBackCard) {
    const back = new THREE.Mesh(makeBevelBoxGeometry(w * 0.96, h * 0.96, 0.018, 0.004), paperMat);
    back.position.set(-w * 0.18, -0.02, -0.032);
    back.rotation.z = 0.15;
    group.add(back);
  }

  return group;
}
