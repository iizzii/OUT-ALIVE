import * as THREE from "three";
import type { CharacterDef, Shot, Vec3 } from "../../schema/town_episode.schema";

export interface VfxLiveActor {
  id: string;
  role: CharacterDef["role"];
  pos: Vec3;
  headPos: Vec3;
  scale: number;
}

export interface VfxUpdateOutput {
  lightningFlash: number;
}

function makeLightningTexture(): THREE.CanvasTexture {
  const cv = document.createElement("canvas");
  cv.width = 256;
  cv.height = 512;
  const ctx = cv.getContext("2d")!;
  ctx.clearRect(0, 0, 256, 512);

  // Deterministic jagged forked bolt from top to bottom
  const drawBolt = (pts: Array<[number, number]>, width: number, alpha: number, color: string) => {
    ctx.save();
    ctx.strokeStyle = color;
    ctx.globalAlpha = alpha;
    ctx.lineWidth = width;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.shadowColor = "#88ccff";
    ctx.shadowBlur = width * 2.8;
    ctx.beginPath();
    ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
    ctx.stroke();
    ctx.restore();
  };

  const mainPts: Array<[number, number]> = [
    [136, 0],
    [118, 56],
    [146, 114],
    [106, 178],
    [138, 240],
    [98, 312],
    [130, 382],
    [112, 462],
    [126, 512],
  ];
  const branchA: Array<[number, number]> = [
    [146, 114],
    [176, 152],
    [194, 210],
    [214, 260],
  ];
  const branchB: Array<[number, number]> = [
    [106, 178],
    [74, 224],
    [52, 286],
    [40, 336],
  ];
  const branchC: Array<[number, number]> = [
    [98, 312],
    [70, 358],
    [60, 412],
  ];

  drawBolt(mainPts, 16, 0.35, "#74baff");
  drawBolt(branchA, 8, 0.30, "#74baff");
  drawBolt(branchB, 8, 0.30, "#74baff");
  drawBolt(branchC, 6, 0.25, "#74baff");
  drawBolt(mainPts, 4.5, 0.96, "#eef7ff");
  drawBolt(branchA, 2.2, 0.85, "#e0f2ff");
  drawBolt(branchB, 2.2, 0.85, "#e0f2ff");
  drawBolt(branchC, 1.8, 0.78, "#d4ecff");

  const tex = new THREE.CanvasTexture(cv);
  tex.needsUpdate = true;
  return tex;
}

function makeWispTexture(): THREE.CanvasTexture {
  const cv = document.createElement("canvas");
  cv.width = 64;
  cv.height = 64;
  const ctx = cv.getContext("2d")!;
  const grad = ctx.createRadialGradient(32, 32, 2, 32, 32, 30);
  grad.addColorStop(0.0, "rgba(235, 248, 255, 0.95)");
  grad.addColorStop(0.32, "rgba(125, 205, 255, 0.58)");
  grad.addColorStop(0.68, "rgba(80, 150, 235, 0.16)");
  grad.addColorStop(1.0, "rgba(60, 120, 220, 0.0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 64);
  const tex = new THREE.CanvasTexture(cv);
  tex.needsUpdate = true;
  return tex;
}

interface DebrisSpec {
  mesh: THREE.Mesh;
  angle: number;
  horizSpeed: number;
  vertSpeed: number;
  spinX: number;
  spinY: number;
  radiusBase: number;
  delay: number;
}

/**
 * PixelFX-inspired zero-dependency procedural horror VFX + closed-form deterministic
 * analytical physics (100% identical across all parallel Remotion cloud render shards).
 */
export class ProceduralHorrorVfx {
  readonly group = new THREE.Group();

  private lightningTex: THREE.CanvasTexture;
  private lightningMat: THREE.MeshBasicMaterial;
  private lightningMesh: THREE.Mesh;
  private lightningLight: THREE.PointLight;

  private wispTex: THREE.CanvasTexture;
  private wispMat: THREE.SpriteMaterial;
  private wisps: THREE.Sprite[] = [];

  private ringGeo: THREE.RingGeometry;
  private ringMat: THREE.MeshBasicMaterial;
  private shockRing: THREE.Mesh;

  private debrisGeo: THREE.DodecahedronGeometry;
  private debrisMat: THREE.MeshStandardMaterial;
  private debris: DebrisSpec[] = [];

  constructor() {
    // 1. Storm Lightning Fork Bolt Billboard + Sky PointLight
    this.lightningTex = makeLightningTexture();
    this.lightningMat = new THREE.MeshBasicMaterial({
      map: this.lightningTex,
      transparent: true,
      opacity: 0,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.DoubleSide,
      fog: false,
    });
    this.lightningMesh = new THREE.Mesh(new THREE.PlaneGeometry(14, 34), this.lightningMat);
    this.lightningMesh.position.set(-10, 14, -45);
    this.lightningMesh.visible = false;
    this.lightningMesh.castShadow = false;
    this.lightningMesh.receiveShadow = false;

    this.lightningLight = new THREE.PointLight("#cbe6ff", 0, 120, 1.0);
    this.lightningLight.position.set(-6, 22, -32);
    this.group.add(this.lightningMesh, this.lightningLight);

    // 2. 10 Spectral Ghost Wisp Orbs
    this.wispTex = makeWispTexture();
    this.wispMat = new THREE.SpriteMaterial({
      map: this.wispTex,
      color: "#a8e0ff",
      transparent: true,
      opacity: 0.72,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    for (let i = 0; i < 10; i++) {
      const sp = new THREE.Sprite(this.wispMat);
      sp.visible = false;
      sp.scale.setScalar(0.32 + (i % 3) * 0.14);
      this.wisps.push(sp);
      this.group.add(sp);
    }

    // 3. Giant Footstep Shockwave Ring + 12 Analytical Ballistic Debris Chunks
    this.ringGeo = new THREE.RingGeometry(0.62, 1.0, 32);
    this.ringGeo.rotateX(-Math.PI / 2);
    this.ringMat = new THREE.MeshBasicMaterial({
      color: "#d9e4f5",
      transparent: true,
      opacity: 0,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    this.shockRing = new THREE.Mesh(this.ringGeo, this.ringMat);
    this.shockRing.visible = false;
    this.shockRing.castShadow = false;
    this.group.add(this.shockRing);

    this.debrisGeo = new THREE.DodecahedronGeometry(0.24, 0);
    this.debrisMat = new THREE.MeshStandardMaterial({
      color: "#3f4654",
      roughness: 0.88,
      metalness: 0.06,
    });
    let seed = 8801;
    const rand = () => {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    };
    for (let i = 0; i < 12; i++) {
      const mesh = new THREE.Mesh(this.debrisGeo, this.debrisMat);
      const s = 0.65 + rand() * 0.95;
      mesh.scale.set(s, s * 0.72, s * 1.15);
      mesh.visible = false;
      mesh.castShadow = false;
      mesh.receiveShadow = false;
      this.group.add(mesh);
      this.debris.push({
        mesh,
        angle: (i / 12) * Math.PI * 2 + (rand() - 0.5) * 0.35,
        horizSpeed: 2.2 + rand() * 2.8,
        vertSpeed: 4.0 + rand() * 3.8,
        spinX: 3.5 + rand() * 4.5,
        spinY: 2.8 + rand() * 4.0,
        radiusBase: 0.8 + rand() * 1.1,
        delay: rand() * 0.14,
      });
    }
  }

  update(
    frame: number,
    tSec: number,
    beatPulse: number,
    audioEnergy: number,
    shot: Shot,
    moodId: string,
    weatherId: string,
    liveActors: VfxLiveActor[],
    isIndoor: boolean
  ): VfxUpdateOutput {
    let lightningFlash = 0;

    // 1. Storm Lightning Fork Bolts (outdoor storm_blackout or rain shots)
    const stormActive = !isIndoor && (moodId === "storm_blackout" || weatherId === "rain");
    if (stormActive) {
      // Deterministic ~3.6s storm cycle with crisp double-strike flash, boosted near beat/energy peaks
      const cyclePos = (tSec + 0.4) % 3.6;
      const strikeA = cyclePos < 0.14 ? Math.pow(1 - cyclePos / 0.14, 1.8) : 0;
      const strikeB = cyclePos >= 0.22 && cyclePos < 0.32 ? Math.pow(1 - (cyclePos - 0.22) / 0.10, 1.6) * 0.65 : 0;
      const beatBoost = beatPulse * audioEnergy > 0.55 ? 0.22 : 0;
      const raw = Math.min(1.0, Math.max(strikeA, strikeB) + beatBoost * (strikeA > 0 || cyclePos < 0.45 ? 1 : 0));

      if (raw > 0.04) {
        const strikeIdx = Math.floor((tSec + 0.4) / 3.6);
        const boltX = -16 + ((strikeIdx * 17) % 33);
        this.lightningMesh.visible = true;
        this.lightningMesh.position.set(boltX, 14, -45);
        this.lightningMesh.scale.set(strikeIdx % 2 === 0 ? 1 : -1, 1, 1);
        this.lightningMat.opacity = raw * 0.92;
        this.lightningLight.intensity = raw * 65;
        this.lightningLight.position.set(boltX * 0.7, 22, -32);
        lightningFlash = Math.min(0.45, raw * 0.45);
      } else {
        this.lightningMesh.visible = false;
        this.lightningLight.intensity = 0;
      }
    } else {
      this.lightningMesh.visible = false;
      this.lightningLight.intensity = 0;
    }

    // 2. Spectral Ghost Wisp Orbs orbiting visible ghost actors
    const ghostActor = liveActors.find((a) => a.role === "ghost");
    if (ghostActor) {
      const gx = ghostActor.pos[0];
      const gy = ghostActor.pos[1] + 0.45;
      const gz = ghostActor.pos[2];
      const pulseMul = 1.0 + beatPulse * 0.28 + audioEnergy * 0.16;
      for (let i = 0; i < this.wisps.length; i++) {
        const sp = this.wisps[i];
        const phase = i * 0.6283 + tSec * (0.9 + (i % 3) * 0.24);
        const orbitR = 0.62 + (i % 4) * 0.18 + Math.sin(tSec * 1.4 + i) * 0.10;
        const rise = ((tSec * 0.42 + i * 0.23) % 1.0) * 1.65;
        sp.visible = true;
        sp.position.set(
          gx + Math.cos(phase) * orbitR,
          gy + rise + Math.sin(phase * 1.7) * 0.16,
          gz + Math.sin(phase * 1.15) * orbitR
        );
        sp.scale.setScalar((0.24 + (i % 3) * 0.10) * pulseMul * (1.0 - rise * 0.30));
      }
      this.wispMat.opacity = 0.56 + beatPulse * 0.24;
    } else {
      for (const sp of this.wisps) sp.visible = false;
    }

    // 3. Giant Footstep Shockwave Ring & Deterministic Closed-Form Ballistic Debris Physics
    const giant = liveActors.find((a) => a.scale >= 2.2);
    if (giant && !isIndoor) {
      const stridePeriod = 2.0;
      const localT = tSec % stridePeriod;
      const dtShock = localT;
      const gx = giant.pos[0];
      const gy = Math.max(0.05, giant.pos[1] + 0.08);
      const gz = giant.pos[2];
      const shakeActive = (shot.shake_strength ?? 0) > 0.05 || beatPulse > 0.18 || dtShock < 1.15;

      if (shakeActive && dtShock < 1.15) {
        const prog = dtShock / 1.15;
        const ease = 1 - Math.pow(1 - prog, 2.2);
        this.shockRing.visible = true;
        this.shockRing.position.set(gx, gy, gz);
        this.shockRing.scale.setScalar(giant.scale * 0.42 + ease * giant.scale * 1.55);
        this.ringMat.opacity = (1 - prog) * (0.42 + audioEnergy * 0.20);
      } else {
        this.shockRing.visible = false;
      }

      // Exact analytical ballistic debris: y(dt) = max(0, v0*dt - 0.5*g*dt*dt) with damped bounce
      const g = 14.5;
      for (const d of this.debris) {
        const dtRaw = localT - d.delay;
        if (dtRaw <= 0 || dtRaw >= 1.65) {
          d.mesh.visible = false;
          continue;
        }
        const tFlight = (2 * d.vertSpeed) / g;
        let y = 0;
        if (dtRaw <= tFlight) {
          y = Math.max(0, d.vertSpeed * dtRaw - 0.5 * g * dtRaw * dtRaw);
        } else {
          // Single damped bounce
          const dt2 = dtRaw - tFlight;
          const vBounce = d.vertSpeed * 0.36;
          y = Math.max(0, vBounce * dt2 - 0.5 * g * dt2 * dt2);
        }
        const r = d.radiusBase * (giant.scale * 0.24) + d.horizSpeed * dtRaw * (giant.scale * 0.18);
        d.mesh.visible = true;
        d.mesh.position.set(gx + Math.cos(d.angle) * r, Math.max(0.05, giant.pos[1] + y), gz + Math.sin(d.angle) * r);
        d.mesh.rotation.set(dtRaw * d.spinX, dtRaw * d.spinY, (frame * 0.01) % Math.PI);
      }
    } else {
      this.shockRing.visible = false;
      for (const d of this.debris) d.mesh.visible = false;
    }

    return { lightningFlash };
  }

  dispose(): void {
    this.lightningMesh.geometry.dispose();
    this.lightningMat.dispose();
    this.lightningTex.dispose();
    this.wispMat.dispose();
    this.wispTex.dispose();
    this.ringGeo.dispose();
    this.ringMat.dispose();
    this.debrisGeo.dispose();
    this.debrisMat.dispose();
  }
}
