import * as THREE from "three";
import { staticFile } from "remotion";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { RGBELoader } from "three/examples/jsm/loaders/RGBELoader.js";

const MODEL_FILES = [
  // CC0 Kenney Suburban & Nature
  "building-type-a.glb",
  "building-type-b.glb",
  "building-type-d.glb",
  "building-type-f.glb",
  "building-type-h.glb",
  "fence.glb",
  "tree-large.glb",
  "tree-small.glb",
  "tree_pineDefaultA.glb",
  "tree_pineRoundA.glb",
  "tree_pineTallA.glb",
  "bear.glb",
  "stairs.glb",
  "pottedPlant.glb",
  "desk.glb",
  "chairDesk.glb",
  // CC0 KayKit Stylized Furniture Bits (sculpted chunky Pixar/Roblox UGC quality!)
  "kaykit_furniture/couch_pillows.gltf",
  "kaykit_furniture/armchair_pillows.gltf",
  "kaykit_furniture/bed_single_A.gltf",
  "kaykit_furniture/cabinet_medium_decorated.gltf",
  "kaykit_furniture/cabinet_small_decorated.gltf",
  "kaykit_furniture/shelf_B_large_decorated.gltf",
  "kaykit_furniture/shelf_B_small_decorated.gltf",
  "kaykit_furniture/lamp_standing.gltf",
  "kaykit_furniture/lamp_table.gltf",
  "kaykit_furniture/pictureframe_large_A.gltf",
  "kaykit_furniture/pictureframe_large_B.gltf",
  "kaykit_furniture/pictureframe_medium.gltf",
  "kaykit_furniture/pictureframe_small_A.gltf",
  "kaykit_furniture/pictureframe_standing_A.gltf",
  "kaykit_furniture/pillow_A.gltf",
  "kaykit_furniture/rug_oval_A.gltf",
  "kaykit_furniture/rug_rectangle_stripes_A.gltf",
  "kaykit_furniture/table_low.gltf",
  "kaykit_furniture/table_small.gltf",
  "kaykit_furniture/book_set.gltf",
  "kaykit_furniture/chair_A_wood.gltf",
  "kaykit_furniture/cactus_medium_A.gltf",
  // CC0 KayKit City Builder Bits (stylized cars, benches, hydrants, bushes!)
  "kaykit_city/car_sedan.gltf",
  "kaykit_city/car_stationwagon.gltf",
  "kaykit_city/car_hatchback.gltf",
  "kaykit_city/bench.gltf",
  "kaykit_city/bush.gltf",
  "kaykit_city/firehydrant.gltf",
  "kaykit_city/streetlight.gltf",
  "kaykit_city/trash_A.gltf",
] as const;

export type GlbModelName = (typeof MODEL_FILES)[number];
export type HdriEnvKind = "night" | "warm" | "day";

const cache = new Map<string, THREE.Group>();
const woodPbrCache: {
  color: THREE.Texture | null;
  normal: THREE.Texture | null;
} = { color: null, normal: null };
const hdriRawCache = new Map<HdriEnvKind, THREE.DataTexture>();

let preloadPromise: Promise<void> | null = null;

function loadTex(url: string, isColor: boolean): Promise<THREE.Texture | null> {
  return new Promise((resolve) => {
    const loader = new THREE.TextureLoader();
    loader.load(
      url,
      (tex) => {
        tex.wrapS = THREE.RepeatWrapping;
        tex.wrapT = THREE.RepeatWrapping;
        if (isColor) tex.colorSpace = THREE.SRGBColorSpace;
        tex.anisotropy = 8;
        resolve(tex);
      },
      undefined,
      () => resolve(null)
    );
  });
}

function loadHdr(kind: HdriEnvKind, file: string): Promise<void> {
  return new Promise((resolve) => {
    const loader = new RGBELoader();
    loader.load(
      staticFile(`hdri/${file}`),
      (tex) => {
        tex.mapping = THREE.EquirectangularReflectionMapping;
        hdriRawCache.set(kind, tex);
        resolve();
      },
      undefined,
      () => resolve()
    );
  });
}

export function preloadAllGlbModels(): Promise<void> {
  if (preloadPromise) return preloadPromise;
  const loader = new GLTFLoader();

  const glbJobs = MODEL_FILES.map(
    (name) =>
      new Promise<void>((resolve) => {
        loader.load(
          staticFile(`models/${name}`),
          (gltf) => {
            const root = gltf.scene;
            root.traverse((obj) => {
              if (obj instanceof THREE.Mesh) {
                obj.castShadow = true;
                obj.receiveShadow = true;
                const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
                for (const m of mats) {
                  if (m && "roughness" in m && typeof m.roughness === "number") {
                    m.roughness = Math.max(0.58, Math.min(0.88, m.roughness));
                  }
                  if (m && "metalness" in m && typeof m.metalness === "number") {
                    m.metalness = Math.min(0.16, m.metalness);
                  }
                }
              }
            });
            cache.set(name, root);
            resolve();
          },
          undefined,
          () => resolve()
        );
      })
  );

  const woodJobs = Promise.all([
    loadTex(staticFile("textures/wood/Wood099_1K-JPG_Color.jpg"), true),
    loadTex(staticFile("textures/wood/Wood099_1K-JPG_NormalGL.jpg"), false),
  ]).then(([c, n]) => {
    woodPbrCache.color = c;
    woodPbrCache.normal = n;
  });

  const hdriJobs = Promise.all([
    loadHdr("night", "eerie_noir.hdr"),
    loadHdr("warm", "warm_vintage.hdr"),
    loadHdr("day", "bizarre_daylight.hdr"),
  ]);

  preloadPromise = Promise.all([...glbJobs, woodJobs, hdriJobs]).then(() => undefined);
  return preloadPromise;
}

/** Builds PMREM prefiltered cubemaps from preloaded 360-deg PolyHaven HDRI maps! */
export function buildHdriPmremMaps(gl: THREE.WebGLRenderer): Record<HdriEnvKind, THREE.Texture | null> {
  const pmrem = new THREE.PMREMGenerator(gl);
  pmrem.compileEquirectangularShader();
  const out: Record<HdriEnvKind, THREE.Texture | null> = { night: null, warm: null, day: null };
  for (const k of ["night", "warm", "day"] as HdriEnvKind[]) {
    const raw = hdriRawCache.get(k);
    if (raw) {
      out[k] = pmrem.fromEquirectangular(raw).texture;
    }
  }
  pmrem.dispose();
  return out;
}

/** Real 1K CC0 PBR residential hardwood with low tiling & matte satin finish (ZERO mirror glare or tiny tiling!). */
export function makeRealWoodFloorMaterial(
  tintHex = "#9c7558",
  repeatX = 2.6,
  repeatY = 2.6
): THREE.MeshStandardMaterial {
  if (woodPbrCache.color) {
    const c = woodPbrCache.color.clone();
    c.repeat.set(repeatX, repeatY);
    c.needsUpdate = true;

    const n = woodPbrCache.normal ? woodPbrCache.normal.clone() : null;
    if (n) {
      n.repeat.set(repeatX, repeatY);
      n.needsUpdate = true;
    }

    return new THREE.MeshStandardMaterial({
      color: new THREE.Color(tintHex),
      map: c,
      normalMap: n,
      normalScale: new THREE.Vector2(0.45, 0.45),
      roughness: 0.90,
      metalness: 0.0,
      envMapIntensity: 0.14,
    });
  }
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color(tintHex),
    roughness: 0.86,
    metalness: 0.0,
  });
}

/** Clones a preloaded CC0 Kenney/KayKit 3D model normalized cleanly to exact targetHeight grounded at y=0. */
export function placeGlb(
  name: GlbModelName,
  targetHeight: number,
  pos: [number, number, number],
  rotY = 0,
  tintHex?: string
): THREE.Group | null {
  const src = cache.get(name);
  if (!src) return null;

  const clone = src.clone(true);
  const box = new THREE.Box3().setFromObject(clone);
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);

  const scale = size.y > 0.001 ? targetHeight / size.y : 1;
  clone.scale.setScalar(scale);
  clone.position.set(-center.x * scale, -box.min.y * scale, -center.z * scale);

  if (tintHex) {
    const tint = new THREE.Color(tintHex);
    clone.traverse((obj) => {
      if (obj instanceof THREE.Mesh && obj.material) {
        const clonedMat = Array.isArray(obj.material)
          ? obj.material.map((m) => m.clone())
          : obj.material.clone();
        const arr = Array.isArray(clonedMat) ? clonedMat : [clonedMat];
        for (const m of arr) {
          if ("color" in m && m.color instanceof THREE.Color) {
            m.color.lerp(tint, 0.30);
          }
        }
        obj.material = clonedMat;
      }
    });
  }

  const wrapper = new THREE.Group();
  wrapper.name = `glb_${name}`;
  wrapper.add(clone);
  wrapper.position.set(pos[0], pos[1], pos[2]);
  wrapper.rotation.y = rotY;
  return wrapper;
}

let cachedGlowTex: THREE.CanvasTexture | null = null;
let cachedFlameTex: THREE.CanvasTexture | null = null;

/** Soft radial volumetric glow halo sprite for streetlamps, lamps, candles & embers. */
export function makeGlowSprite(colorHex: string, size = 2.0, opacity = 0.55): THREE.Sprite {
  if (!cachedGlowTex) {
    const cv = document.createElement("canvas");
    cv.width = 128;
    cv.height = 128;
    const ctx = cv.getContext("2d")!;
    const g = ctx.createRadialGradient(64, 64, 2, 64, 64, 62);
    g.addColorStop(0, "rgba(255,255,255,1)");
    g.addColorStop(0.28, "rgba(255,245,220,0.55)");
    g.addColorStop(0.65, "rgba(255,220,160,0.14)");
    g.addColorStop(1, "rgba(255,200,120,0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 128, 128);
    cachedGlowTex = new THREE.CanvasTexture(cv);
    cachedGlowTex.colorSpace = THREE.SRGBColorSpace;
  }
  const mat = new THREE.SpriteMaterial({
    map: cachedGlowTex,
    color: new THREE.Color(colorHex),
    transparent: true,
    opacity,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const sp = new THREE.Sprite(mat);
  sp.scale.set(size, size, 1);
  return sp;
}

/** Organic flickering teardrop flame sprite for realistic fireplaces & candles. */
export function makeFlameSprite(width = 0.42, height = 0.68, opacity = 0.92): THREE.Sprite {
  if (!cachedFlameTex) {
    const cv = document.createElement("canvas");
    cv.width = 128;
    cv.height = 192;
    const ctx = cv.getContext("2d")!;
    ctx.clearRect(0, 0, 128, 192);

    ctx.save();
    ctx.beginPath();
    ctx.moveTo(64, 14);
    ctx.bezierCurveTo(106, 78, 112, 142, 64, 178);
    ctx.bezierCurveTo(16, 142, 22, 78, 64, 14);
    ctx.closePath();
    const g1 = ctx.createLinearGradient(64, 14, 64, 180);
    g1.addColorStop(0, "rgba(255,60,15,0.0)");
    g1.addColorStop(0.25, "rgba(255,95,20,0.85)");
    g1.addColorStop(0.68, "rgba(255,180,45,0.95)");
    g1.addColorStop(1, "rgba(255,220,120,0.0)");
    ctx.fillStyle = g1;
    ctx.fill();

    ctx.beginPath();
    ctx.moveTo(64, 64);
    ctx.bezierCurveTo(88, 108, 90, 152, 64, 170);
    ctx.bezierCurveTo(38, 152, 40, 108, 64, 64);
    ctx.closePath();
    const g2 = ctx.createRadialGradient(64, 142, 4, 64, 126, 48);
    g2.addColorStop(0, "rgba(255,255,240,1.0)");
    g2.addColorStop(0.55, "rgba(255,235,130,0.9)");
    g2.addColorStop(1, "rgba(255,140,30,0.0)");
    ctx.fillStyle = g2;
    ctx.fill();
    ctx.restore();

    cachedFlameTex = new THREE.CanvasTexture(cv);
    cachedFlameTex.colorSpace = THREE.SRGBColorSpace;
  }
  const mat = new THREE.SpriteMaterial({
    map: cachedFlameTex,
    transparent: true,
    opacity,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const sp = new THREE.Sprite(mat);
  sp.scale.set(width, height, 1);
  return sp;
}
