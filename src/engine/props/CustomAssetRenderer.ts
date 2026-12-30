import * as THREE from "three";
import customAssetsFile from "../../data/custom_assets.json";
import type { Shot } from "../../schema/town_episode.schema";

export interface CustomAssetBlueprint {
  id: string;
  name: string;
  description?: string;
  category?: string;
  height?: number;
  focusY?: number;
  code: string;
}

export interface CustomAssetInstance {
  id: string;
  group: THREE.Group;
  focusY: number;
  update: (tSec: number, shot: Shot, shotProg: number) => void;
}

interface CustomAssetsFileShape {
  version?: number;
  assets: Record<string, CustomAssetBlueprint>;
}

const REGISTRY = customAssetsFile as unknown as CustomAssetsFileShape;

function sanitizeAssetMaterial(mat: THREE.Material): void {
  const m = mat as THREE.MeshStandardMaterial & THREE.MeshLambertMaterial;
  if (!m || !("color" in m) || !(m.color instanceof THREE.Color)) return;
  if ("metalness" in m && typeof m.metalness === "number") {
    m.metalness = Math.min(m.metalness, 0.18);
    if ("roughness" in m && typeof m.roughness === "number") {
      m.roughness = Math.max(0.30, m.roughness);
    }
  }
  if ("emissive" in m && m.emissive instanceof THREE.Color) {
    const sum = m.emissive.r + m.emissive.g + m.emissive.b;
    if (sum < 0.04) {
      if (m.map && "emissiveMap" in m && !m.emissiveMap) {
        m.emissiveMap = m.map;
      }
      m.emissive.copy(m.color);
      m.emissiveIntensity = Math.max(m.emissiveIntensity || 0, 0.16);
    }
  }
}

export function getCustomAssetBlueprint(
  assetId: string,
  inlineAssets?: Record<string, CustomAssetBlueprint> | null
): CustomAssetBlueprint | null {
  return inlineAssets?.[assetId] ?? REGISTRY?.assets?.[assetId] ?? null;
}

export function buildCustomAsset(
  assetId: string,
  inlineAssets?: Record<string, CustomAssetBlueprint> | null
): CustomAssetInstance | null {
  const bp = getCustomAssetBlueprint(assetId, inlineAssets);
  if (!bp) return null;

  const root = new THREE.Group();
  root.name = `custom_asset_${bp.id}`;
  let codeUpdate: ((t: number, shot: Shot, prog: number) => void) | null = null;

  if (bp.code && bp.code.trim()) {
    try {
      const fn = new Function("THREE", "root", bp.code);
      const out = fn(THREE, root);
      if (out instanceof THREE.Object3D && out !== root) {
        root.add(out);
      } else if (out && typeof out === "object") {
        if (out.object instanceof THREE.Object3D && out.object !== root) root.add(out.object);
        if (typeof out.update === "function") codeUpdate = out.update;
      }
      if (!codeUpdate && typeof root.userData?.update === "function") {
        codeUpdate = root.userData.update;
      }
      root.traverse((obj) => {
        if (obj instanceof THREE.Mesh) {
          obj.castShadow = true;
          obj.receiveShadow = true;
          if (Array.isArray(obj.material)) {
            obj.material.forEach(sanitizeAssetMaterial);
          } else if (obj.material) {
            sanitizeAssetMaterial(obj.material);
          }
        }
      });
    } catch (err) {
      console.warn(`[CustomAssetRenderer] Error building '${bp.id}':`, err);
    }
  }

  return {
    id: bp.id,
    group: root,
    focusY: typeof bp.focusY === "number" ? bp.focusY : 1.0,
    update(tSec, shot, shotProg) {
      if (codeUpdate) {
        try {
          codeUpdate(tSec, shot, shotProg);
        } catch {
          // Never crash render on custom prop update
        }
      }
    },
  };
}
