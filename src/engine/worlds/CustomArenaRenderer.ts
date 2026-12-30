import * as THREE from "three";
import customArenasFile from "../../data/custom_arenas.json";
import type { SceneState, Shot, Vec3 } from "../../schema/town_episode.schema";

export interface CustomArenaBlueprint {
  id: string;
  name: string;
  description?: string;
  mood?: string;
  ground_color?: string;
  is_indoor?: boolean;
  anchors?: Record<string, Vec3>;
  code: string;
}

export interface CustomArenaBuilt {
  id: string;
  group: THREE.Group;
  anchors: Record<string, Vec3>;
  isIndoor: boolean;
  update: (tSec: number, state: SceneState, shot: Shot, shotProg: number) => void;
}

interface CustomArenasFileShape {
  version?: number;
  arenas: Record<string, CustomArenaBlueprint>;
}

const REGISTRY = customArenasFile as unknown as CustomArenasFileShape;

export const DEFAULT_CUSTOM_ANCHORS: Record<string, Vec3> = {
  center: [0, 0, 0.4],
  left: [-1.8, 0, 0.4],
  right: [1.8, 0, 0.4],
  near: [0, 0, 3.0],
  far: [0, 0, -6.5],
};

function sanitizeCustomMaterial(mat: THREE.Material): void {
  const m = mat as THREE.MeshStandardMaterial & THREE.MeshLambertMaterial;
  if (!m || !("color" in m) || !(m.color instanceof THREE.Color)) return;
  if ("metalness" in m && typeof m.metalness === "number") {
    m.metalness = Math.min(m.metalness, 0.18);
    if ("roughness" in m && typeof m.roughness === "number") {
      m.roughness = Math.max(0.32, m.roughness);
    }
  }
  if ("emissive" in m && m.emissive instanceof THREE.Color) {
    const sum = m.emissive.r + m.emissive.g + m.emissive.b;
    if (sum < 0.04) {
      if (m.map && "emissiveMap" in m && !m.emissiveMap) {
        m.emissiveMap = m.map;
      }
      m.emissive.copy(m.color);
      m.emissiveIntensity = Math.max(m.emissiveIntensity || 0, 0.14);
    }
  }
}

export function getCustomArenaBlueprint(
  arenaId: string,
  inlineArenas?: Record<string, CustomArenaBlueprint> | null
): CustomArenaBlueprint | null {
  return inlineArenas?.[arenaId] ?? REGISTRY?.arenas?.[arenaId] ?? null;
}

export function buildCustomArena(
  arenaId: string,
  inlineArenas?: Record<string, CustomArenaBlueprint> | null
): CustomArenaBuilt | null {
  const bp = getCustomArenaBlueprint(arenaId, inlineArenas);
  if (!bp) return null;

  const root = new THREE.Group();
  root.name = `custom_arena_${bp.id}`;

  // Clean grounded floor plane so characters & shadows never float over empty void
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(80, 80).rotateX(-Math.PI / 2),
    new THREE.MeshStandardMaterial({
      color: bp.ground_color || "#1f2633",
      roughness: 0.85,
      metalness: 0.04,
    })
  );
  ground.position.y = -0.005;
  ground.receiveShadow = true;
  root.add(ground);

  let codeUpdate: ((t: number, shot: Shot, prog: number, state: SceneState) => void) | null = null;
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
        if (obj instanceof THREE.Mesh && obj !== ground) {
          obj.castShadow = true;
          obj.receiveShadow = true;
          if (Array.isArray(obj.material)) {
            obj.material.forEach(sanitizeCustomMaterial);
          } else if (obj.material) {
            sanitizeCustomMaterial(obj.material);
          }
        }
      });
    } catch (err) {
      console.warn(`[CustomArenaRenderer] Error building '${bp.id}':`, err);
    }
  }

  return {
    id: bp.id,
    group: root,
    anchors: { ...DEFAULT_CUSTOM_ANCHORS, ...(bp.anchors ?? {}) },
    isIndoor: Boolean(bp.is_indoor),
    update(tSec, state, shot, shotProg) {
      if (codeUpdate) {
        try {
          codeUpdate(tSec, shot, shotProg, state);
        } catch {
          // Never crash render on custom update glitch
        }
      }
    },
  };
}
