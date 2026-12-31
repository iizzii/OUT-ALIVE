import * as THREE from "three";
import type {
  CharacterDef,
  FaceExpression,
  HairId,
  HatId,
  HeldPropId,
  OutfitId,
  ShotCrowd,
  Vec3,
} from "../../schema/town_episode.schema";
import { RobloxCharacter } from "./RobloxRig";

const SKIN_TONES = ["#f4cfb0", "#e6b48c", "#c68b59", "#8d5524", "#f0d3be", "#d8a074"];
const SHIRT_COLORS = ["#324a6e", "#5e3340", "#2f5747", "#6b5532", "#473c63", "#2c3d4f", "#7a3b3b", "#3d5a58"];
const PANTS_COLORS = ["#1e2430", "#242834", "#2c2623", "#1b2636", "#2c3038"];
const ACCENT_COLORS = ["#c8343d", "#d8a040", "#4b8ec2", "#8e5ea2", "#4e9a6e"];
const HAIR_COLORS = ["#241812", "#4a3222", "#141418", "#7d5836", "#9a7e4f", "#5e2a1e", "#b9bdc7"];
const TOWN_OUTFITS: OutfitId[] = ["town_resident", "winter_coat", "kid_hoodie", "detective_coat", "school_uniform"];
const TOWN_HAIRS: HairId[] = ["messy_boy", "parted_short", "bob_cut", "ponytail", "curly_mop", "long_dark", "bald"];
const TOWN_HATS: HatId[] = ["none", "none", "none", "beanie", "cap", "hood_up", "winter_ushanka"];

interface CrowdSlot {
  rig: RobloxCharacter;
  seedOffset: number;
  baseX: number;
  baseZ: number;
  speedMul: number;
  dirSign: number;
}

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeCrowdCharacterDef(index: number, silhouetteMode: boolean): CharacterDef {
  const rng = mulberry32(9137 + index * 7919);
  const pick = <T,>(arr: T[]): T => arr[Math.floor(rng() * arr.length)];
  const isChild = !silhouetteMode && rng() < 0.22;
  const scale = silhouetteMode ? 0.98 + rng() * 0.22 : isChild ? 0.78 + rng() * 0.1 : 0.92 + rng() * 0.16;

  return {
    id: `crowd_${index}`,
    name: `Townsperson ${index + 1}`,
    role: isChild ? "kid" : "male",
    gender: rng() < 0.5 ? "male" : "female",
    age_group: isChild ? "kid" : "adult",
    skin_color: silhouetteMode ? "#161a24" : pick(SKIN_TONES),
    shirt_color: silhouetteMode ? "#10131b" : pick(SHIRT_COLORS),
    pants_color: silhouetteMode ? "#0b0d14" : pick(PANTS_COLORS),
    accent_color: silhouetteMode ? "#262b38" : pick(ACCENT_COLORS),
    hair_color: silhouetteMode ? "#0c0e14" : pick(HAIR_COLORS),
    outfit: silhouetteMode ? "shadow_figure" : isChild ? "kid_hoodie" : pick(TOWN_OUTFITS),
    hair: silhouetteMode ? "bald" : pick(TOWN_HAIRS),
    hat: silhouetteMode ? (rng() < 0.4 ? "doorman_fedora" : "none") : pick(TOWN_HATS),
    accessory: silhouetteMode ? "none" : rng() < 0.28 ? "scarf" : "none",
    scale,
  };
}

export class CrowdSystem {
  readonly group = new THREE.Group();
  private regularPool: CrowdSlot[] = [];
  private silhouettePool: CrowdSlot[] = [];

  private ensurePool(pool: CrowdSlot[], needed: number, silhouetteMode: boolean): void {
    while (pool.length < needed) {
      const idx = pool.length;
      const def = makeCrowdCharacterDef(idx, silhouetteMode);
      const rig = new RobloxCharacter(def);
      rig.root.traverse((obj) => {
        if (obj instanceof THREE.Mesh) obj.castShadow = false;
      });
      rig.root.visible = false;
      this.group.add(rig.root);
      const rng = mulberry32(4211 + idx * 3571 + (silhouetteMode ? 999 : 0));
      pool.push({
        rig,
        seedOffset: rng() * Math.PI * 2,
        baseX: (rng() - 0.5) * 2,
        baseZ: (rng() - 0.5) * 2,
        speedMul: 0.75 + rng() * 0.55,
        dirSign: rng() < 0.5 ? 1 : -1,
      });
    }
  }

  hideAll(): void {
    for (const s of this.regularPool) s.rig.root.visible = false;
    for (const s of this.silhouettePool) s.rig.root.visible = false;
  }

  update(
    crowd: ShotCrowd | undefined,
    centerPos: Vec3,
    focusPos: Vec3,
    tSec: number,
    shotProg: number,
    flashBurst: number
  ): void {
    this.hideAll();
    if (!crowd || crowd.count <= 0) return;

    const count = Math.min(24, Math.max(0, Math.round(crowd.count)));
    const isSil = crowd.behavior === "silhouettes";
    const pool = isSil ? this.silhouettePool : this.regularPool;
    this.ensurePool(pool, count, isSil);

    const rng = mulberry32((crowd.seed ?? 17) * 2654435761);
    const spreadX = Math.max(1.5, crowd.spread_x ?? 6.5);
    const spreadZ = Math.max(1.5, crowd.spread_z ?? 6.0);
    const baseFacingRad = THREE.MathUtils.degToRad(crowd.facing_deg ?? 0);
    const heldProp: HeldPropId = crowd.held_prop ?? "none";

    for (let i = 0; i < count; i++) {
      const slot = pool[i];
      const u1 = rng();
      const u2 = rng();
      const u3 = rng();

      let wx = centerPos[0] + (u1 - 0.5) * spreadX * 2;
      let wz = centerPos[2] + (u2 - 0.5) * spreadZ * 2;
      const wy = centerPos[1];
      let facingRad = baseFacingRad + (u3 - 0.5) * 0.45;
      let pose: CharacterDef["role"] extends string ? Parameters<RobloxCharacter["update"]>[0]["pose"] : never =
        "idle_breathe";
      let expression: FaceExpression = crowd.expression ?? "uneasy";
      let headYawDeg = 0;
      let headPitchDeg = 0;

      if (crowd.behavior === "stroll") {
        // Organic two-way town sidewalk & plaza walking
        const laneDir = i % 2 === 0 ? 1 : -1;
        const drift = ((tSec * 0.95 * slot.speedMul + u3 * 8) % (spreadZ * 2)) - spreadZ;
        wz = centerPos[2] + drift * laneDir;
        wx = centerPos[0] + (laneDir > 0 ? 1 : -1) * (1.4 + u1 * Math.max(1.2, spreadX - 1.4));
        facingRad = laneDir > 0 ? 0 : Math.PI;
        pose = "walk";
        expression = crowd.expression ?? "deadpan";
      } else if (crowd.behavior === "watch_freeze") {
        // Crowd frozen dead-still staring up/out toward the threat
        const angle = (i / Math.max(1, count)) * Math.PI * 1.15 - Math.PI * 0.575;
        const radius = 2.2 + (i % 3) * (spreadZ * 0.28) + u2 * 1.1;
        wx = centerPos[0] + Math.sin(angle) * Math.min(spreadX, radius * 1.15);
        wz = centerPos[2] + Math.cos(angle) * (radius * 0.55) - 0.6;
        facingRad = Math.atan2(focusPos[0] - wx, focusPos[2] - wz);
        pose = i % 4 === 0 ? "point_tremble" : "freeze_stiff";
        expression = crowd.expression ?? "wide_eyed_dread";
        headPitchDeg = focusPos[1] > 3.5 ? 24 : 6;
      } else if (crowd.behavior === "flee_panic") {
        // Staggered panicked townspeople sprinting away from danger
        const runDist = shotProg * (4.2 + slot.speedMul * 3.8);
        const dirX = Math.sin(baseFacingRad);
        const dirZ = Math.cos(baseFacingRad);
        wx = centerPos[0] + (u1 - 0.5) * spreadX * 1.6 + dirX * runDist;
        wz = centerPos[2] + (u2 - 0.5) * spreadZ * 1.2 + dirZ * runDist;
        facingRad = baseFacingRad + Math.sin(tSec * 2 + slot.seedOffset) * 0.14;
        pose = "run_panic";
        expression = crowd.expression ?? "shocked";
        headYawDeg = i % 3 === 0 ? 28 : 0;
      } else if (crowd.behavior === "gather_plaza") {
        // Town crowd gathered in a semicircle listening/witnessing
        const frac = count > 1 ? i / (count - 1) : 0.5;
        const ring = Math.floor(i / 7);
        const arc = (frac - 0.5) * Math.PI * 1.25;
        const r = 2.4 + ring * 1.35 + u2 * 0.55;
        wx = centerPos[0] + Math.sin(arc) * Math.min(spreadX, r * 1.15);
        wz = centerPos[2] + Math.cos(arc) * Math.min(spreadZ, r * 0.78);
        facingRad = Math.atan2(focusPos[0] - wx, focusPos[2] - wz);
        pose = i % 5 === 0 ? "peek_lean" : "idle_breathe";
        expression = crowd.expression ?? "suspicious";
      } else if (crowd.behavior === "chase_active") {
        // Energetic crowd rushing across the street / waving / pursuing
        const dash = ((shotProg * 1.35 + u3 * 0.45) % 1.0) * spreadX * 1.7 - spreadX * 0.85;
        wx = centerPos[0] + dash * slot.dirSign;
        wz = centerPos[2] + (u2 - 0.5) * spreadZ * 1.2;
        facingRad = slot.dirSign > 0 ? Math.PI * 0.5 : -Math.PI * 0.5;
        pose = i % 2 === 0 ? "run_panic" : "reach_hand";
        expression = crowd.expression ?? "shocked";
      } else if (crowd.behavior === "huddle_fear") {
        // Tight nervous cluster crouching & holding lights in the dark
        const ang = (i / Math.max(1, count)) * Math.PI * 2;
        const rad = 0.85 + u1 * Math.min(2.6, spreadX * 0.45);
        wx = centerPos[0] + Math.cos(ang) * rad;
        wz = centerPos[2] + Math.sin(ang) * rad * 0.75;
        facingRad = Math.atan2(focusPos[0] - wx, focusPos[2] - wz);
        pose = i % 2 === 0 ? "hide_crouch" : "peek_lean";
        expression = crowd.expression ?? "wide_eyed_dread";
      } else if (crowd.behavior === "silhouettes") {
        // Uncanny motionless dark figures standing around the foggy perimeter
        const frac = count > 1 ? i / (count - 1) : 0.5;
        const arc = (frac - 0.5) * Math.PI * 1.4;
        const r = Math.max(3.6, spreadZ * 0.85) + u2 * 2.5;
        wx = centerPos[0] + Math.sin(arc) * Math.min(spreadX * 1.35, r);
        wz = centerPos[2] - Math.abs(Math.cos(arc)) * r;
        facingRad = Math.atan2(focusPos[0] - wx, focusPos[2] - wz);
        pose = "freeze_stiff";
        expression = "hollow_shadow";
      }

      slot.rig.root.visible = true;
      slot.rig.root.position.set(wx, wy, wz);
      slot.rig.root.rotation.set(0, facingRad, 0);
      slot.rig.update({
        pose,
        expression,
        heldProp: i % 3 === 0 ? heldProp : "none",
        headYawDeg,
        headPitchDeg,
        tSec: tSec + slot.seedOffset,
        shotProg,
        isSpeaking: false,
        flashBurst,
      });
    }
  }
}
