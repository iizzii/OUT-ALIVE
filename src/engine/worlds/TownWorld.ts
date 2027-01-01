import * as THREE from "three";
import type {
  MoodPresetId,
  Shot,
  ShotCameraType,
  TownEpisode,
  TownSetId,
  Vec3,
} from "../../schema/town_episode.schema";
import { CrowdSystem } from "../characters/CrowdSystem";
import { RobloxCharacter } from "../characters/RobloxRig";
import {
  computeShotCamera,
  resolveAnchor,
  shotIndexAt,
  type LiveActorAnchor,
  type LivePropAnchor,
} from "../director";
import {
  buildCustomAsset,
  type CustomAssetBlueprint,
  type CustomAssetInstance,
} from "../props/CustomAssetRenderer";
import { bakePolaroidPhotos, build3DPolaroidCard } from "../props/Polaroid3D";
import {
  buildCustomArena,
  type CustomArenaBlueprint,
  type CustomArenaBuilt,
} from "./CustomArenaRenderer";
import type { HdriEnvKind } from "./glbLoader";
import { MOOD_PRESETS, type MoodConfig } from "./moods";
import { buildTownSet, WeatherSystem, type TownSetInstance } from "./townSets";
import { ProceduralHorrorVfx, type VfxLiveActor } from "../vfx/ProceduralHorrorVfx";

export interface WorldFrameOutput {
  mood: MoodConfig;
  moodId: MoodPresetId;
  hdriKind: HdriEnvKind;
  flashAlpha: number;
  cameraType: ShotCameraType;
  focusTarget: Vec3;
  focusDistance: number;
  shockPulse: number;
  beatPulse: number;
  audioEnergy: number;
}

const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

function sampleAudioSync(
  sync: TownEpisode["audio_sync"],
  frame: number,
  fps: number
): { beatPulse: number; energy: number } {
  if (!sync) return { beatPulse: 0, energy: 0 };
  let beatPulse = 0;
  const bfs = sync.beat_frames ?? [];
  for (let i = 0; i < bfs.length; i++) {
    const dt = frame - bfs[i];
    if (dt >= 0 && dt <= 7) {
      const p = Math.exp(-dt * 0.48);
      if (p > beatPulse) beatPulse = p;
    } else if (bfs[i] > frame) {
      break;
    }
  }
  const curve = sync.energy_curve ?? [];
  let energy = 0;
  if (curve.length > 0) {
    const hz = Math.max(1, sync.energy_hz ?? 10);
    const tSec = frame / Math.max(1, fps);
    const idx = Math.max(0, Math.min(curve.length - 1, Math.floor(tSec * hz)));
    energy = curve[idx] ?? 0;
  }
  return { beatPulse, energy };
}

function makeGradientSkyDome(): { mesh: THREE.Mesh; mat: THREE.ShaderMaterial } {
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    uniforms: {
      uTop: { value: new THREE.Color("#0a1122") },
      uHorizon: { value: new THREE.Color("#233554") },
      uCloudTint: { value: new THREE.Color("#8ea8d8") },
      uTime: { value: 0 },
      uStarStrength: { value: 0.7 },
    },
    vertexShader: `
      varying vec3 vWorldPos;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: `
      uniform vec3 uTop;
      uniform vec3 uHorizon;
      uniform vec3 uCloudTint;
      uniform float uTime;
      uniform float uStarStrength;
      varying vec3 vWorldPos;

      float hash21(vec2 p) {
        p = fract(p * vec2(123.34, 456.21));
        p += dot(p, p + 45.32);
        return fract(p.x * p.y);
      }

      float vnoise(vec2 p) {
        vec2 i = floor(p);
        vec2 f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        float a = hash21(i);
        float b = hash21(i + vec2(1.0, 0.0));
        float c = hash21(i + vec2(0.0, 1.0));
        float d = hash21(i + vec2(1.0, 1.0));
        return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
      }

      void main() {
        vec3 dir = normalize(vWorldPos);
        float h = clamp(dir.y * 1.45 + 0.08, 0.0, 1.0);
        vec3 col = mix(uHorizon, uTop, pow(h, 0.72));

        // Subtle atmospheric horizon glow band
        float band = exp(-abs(dir.y - 0.03) * 7.5);
        col += uCloudTint * band * 0.16;

        // Fast 2-octave procedural drifting clouds across upper sky
        if (dir.y > 0.02) {
          vec2 uv = dir.xz / max(0.18, dir.y) * 1.15 + vec2(uTime * 0.012, uTime * 0.005);
          float c1 = vnoise(uv);
          float c2 = vnoise(uv * 2.15 + vec2(3.7, -1.9));
          float cloud = smoothstep(0.50, 0.84, c1 * 0.65 + c2 * 0.35);
          float fade = smoothstep(0.02, 0.24, dir.y) * (1.0 - smoothstep(0.75, 1.0, dir.y) * 0.35);
          col = mix(col, mix(uCloudTint, vec3(0.95, 0.97, 1.0), 0.18), cloud * fade * 0.32);
        }

        // Crisp twinkling night stars
        if (uStarStrength > 0.05 && dir.y > 0.14) {
          vec2 suv = floor(dir.xz / max(0.22, dir.y) * 78.0);
          float s = hash21(suv);
          if (s > 0.992) {
            float tw = 0.6 + 0.4 * sin(uTime * 2.2 + s * 220.0);
            float smask = smoothstep(0.14, 0.38, dir.y) * tw;
            col += vec3(0.92, 0.95, 1.0) * smask * uStarStrength * 0.9;
          }
        }

        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(160, 28, 18), mat);
  return { mesh, mat };
}

function makeDistantHorizonBackdrop(): {
  group: THREE.Group;
  oceanArcGroup: THREE.Group;
  mat: THREE.MeshBasicMaterial;
  lightsMat: THREE.PointsMaterial;
  geometries: THREE.BufferGeometry[];
} {
  const group = new THREE.Group();
  const oceanArcGroup = new THREE.Group();
  const mat = new THREE.MeshBasicMaterial({ color: "#152544", fog: false });
  const geometries: THREE.BufferGeometry[] = [];

  // 26 deterministic low-poly mountain/ridge cones ringing the horizon (zero shadow cost!)
  let seed = 4219;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  for (let i = 0; i < 26; i++) {
    const ang = (i / 26) * Math.PI * 2 + (rand() - 0.5) * 0.12;
    const dist = 84 + rand() * 12;
    const radius = 14 + rand() * 12;
    const height = 16 + rand() * 22;
    const x = Math.sin(ang) * dist;
    const z = Math.cos(ang) * dist;
    const geo = new THREE.ConeGeometry(radius, height, 5);
    geometries.push(geo);
    const peak = new THREE.Mesh(geo, mat);
    peak.position.set(x, -3 + height * 0.5, z);
    peak.rotation.y = rand() * Math.PI * 2;
    peak.castShadow = false;
    peak.receiveShadow = false;
    if (z < -25 && Math.abs(x) < 48) {
      oceanArcGroup.add(peak);
    } else {
      group.add(peak);
    }
  }
  group.add(oceanArcGroup);

  // ~140 warm distant valley/town lights ringing the horizon base for vast region depth
  const lightCount = 140;
  const posArr = new Float32Array(lightCount * 3);
  for (let i = 0; i < lightCount; i++) {
    const ang = rand() * Math.PI * 2;
    const r = 78 + rand() * 10;
    const x = Math.sin(ang) * r;
    const z = Math.cos(ang) * r;
    // Keep front bay sea mostly open for distant lights clarity while allowing side coastline towns
    posArr[i * 3] = x;
    posArr[i * 3 + 1] = 0.6 + rand() * 3.9;
    posArr[i * 3 + 2] = z;
  }
  const lGeo = new THREE.BufferGeometry();
  lGeo.setAttribute("position", new THREE.BufferAttribute(posArr, 3));
  geometries.push(lGeo);
  const lightsMat = new THREE.PointsMaterial({
    color: "#ffcf80",
    size: 0.9,
    transparent: true,
    opacity: 0.72,
    depthWrite: false,
    fog: false,
  });
  const valleyLights = new THREE.Points(lGeo, lightsMat);
  valleyLights.castShadow = false;
  valleyLights.receiveShadow = false;
  group.add(valleyLights);

  return { group, oceanArcGroup, mat, lightsMat, geometries };
}

/** Resolves any active sub-cut beat inside a shot for 2.2-3.2s viral cinematic pacing! */
function resolveEffectiveBeat(shot: Shot, shotProg: number): { effectiveShot: Shot; beatProg: number } {
  const subs = shot.sub_cuts ?? [];
  if (subs.length === 0) return { effectiveShot: shot, beatProg: shotProg };

  const sorted = [...subs].sort((a, b) => a.at_prog - b.at_prog);
  let activeIdx = -1;
  for (let i = 0; i < sorted.length; i++) {
    if (shotProg >= sorted[i].at_prog) activeIdx = i;
  }

  if (activeIdx === -1) {
    const endP = sorted[0].at_prog;
    return { effectiveShot: shot, beatProg: clamp01(shotProg / Math.max(0.05, endP)) };
  }

  const sc = sorted[activeIdx];
  const startP = sc.at_prog;
  const endP = activeIdx + 1 < sorted.length ? sorted[activeIdx + 1].at_prog : 1.0;
  const beatProg = clamp01((shotProg - startP) / Math.max(0.05, endP - startP));

  const effectiveShot: Shot = {
    ...shot,
    camera: sc.camera,
    focus_actor: sc.focus_actor ?? shot.focus_actor,
    focus_anchor: sc.focus_anchor ?? shot.focus_anchor,
    dolly_strength: sc.dolly_strength ?? shot.dolly_strength,
    dutch_deg: sc.dutch_deg ?? shot.dutch_deg,
    shake_strength: sc.shake_strength ?? shot.shake_strength,
    mood: sc.mood ?? shot.mood,
    actors: sc.actors ?? shot.actors,
    extra_props: sc.extra_props ?? shot.extra_props,
    crowd: sc.crowd ?? shot.crowd,
  };
  return { effectiveShot, beatProg };
}

export class TownWorld {
  readonly root = new THREE.Group();
  private episode: TownEpisode;
  private sets = new Map<TownSetId, TownSetInstance>();
  private customArenas = new Map<string, CustomArenaBuilt>();
  private customProps = new Map<string, CustomAssetInstance>();
  private actors = new Map<string, RobloxCharacter>();
  private crowds = new CrowdSystem();
  private weather = new WeatherSystem();
  private vfx = new ProceduralHorrorVfx();
  private polaroidsBaked = false;

  private skyDome: { mesh: THREE.Mesh; mat: THREE.ShaderMaterial };
  private horizonBackdrop: ReturnType<typeof makeDistantHorizonBackdrop>;
  private hemiLight: THREE.HemisphereLight;
  private keyLight: THREE.DirectionalLight;
  private keyTarget = new THREE.Object3D();
  private rimLight: THREE.DirectionalLight;
  private rimTarget = new THREE.Object3D();
  private camFillLight: THREE.PointLight;
  private moonMesh: THREE.Mesh;
  private bgColor = new THREE.Color("#121c30");
  private fog = new THREE.FogExp2("#1a2842", 0.020);

  constructor(episode: TownEpisode) {
    this.episode = episode;
    const inlineArenas = (episode.custom_arenas ?? null) as Record<string, CustomArenaBlueprint> | null;
    const inlineAssets = (episode.custom_assets ?? null) as Record<string, CustomAssetBlueprint> | null;

    const usedSets = new Set<TownSetId>();
    const usedCustomArenas = new Set<string>();
    const usedCustomAssets = new Set<string>();

    for (const s of episode.shots) {
      if (s.custom_arena) {
        usedCustomArenas.add(s.custom_arena);
      } else {
        usedSets.add(s.set);
      }
      for (const epProp of s.extra_props ?? []) {
        usedCustomAssets.add(epProp.asset_id);
      }
      for (const sc of s.sub_cuts ?? []) {
        for (const epProp of sc.extra_props ?? []) {
          usedCustomAssets.add(epProp.asset_id);
        }
      }
    }

    for (const sid of usedSets) {
      const built = buildTownSet(sid);
      built.group.visible = false;
      this.sets.set(sid, built);
      this.root.add(built.group);
    }

    for (const aid of usedCustomArenas) {
      const built = buildCustomArena(aid, inlineArenas);
      if (built) {
        built.group.visible = false;
        this.customArenas.set(aid, built);
        this.root.add(built.group);
      } else if (!this.sets.has("suburban_night_street")) {
        const fb = buildTownSet("suburban_night_street");
        fb.group.visible = false;
        this.sets.set("suburban_night_street", fb);
        this.root.add(fb.group);
      }
    }

    for (const pid of usedCustomAssets) {
      if (pid === "custom_polaroid_toddler" || pid === "custom_polaroid_necklace") {
        const holder = new THREE.Group();
        holder.name = `dynamic_3d_${pid}`;
        holder.visible = false;
        this.customProps.set(pid, {
          id: pid,
          group: holder,
          focusY: pid === "custom_polaroid_toddler" ? 1.05 : 1.18,
          update(tSec) {
            const card = holder.children[0];
            if (card) {
              card.rotation.z = (pid === "custom_polaroid_toddler" ? -0.04 : 0.03) + Math.sin(tSec * 2.2) * 0.018;
            }
          },
        });
        this.root.add(holder);
        continue;
      }
      const built = buildCustomAsset(pid, inlineAssets);
      if (built) {
        built.group.visible = false;
        this.customProps.set(pid, built);
        this.root.add(built.group);
      }
    }

    for (const cdef of episode.characters) {
      const rig = new RobloxCharacter(cdef);
      rig.root.visible = false;
      this.actors.set(cdef.id, rig);
      this.root.add(rig.root);
    }

    this.skyDome = makeGradientSkyDome();
    this.horizonBackdrop = makeDistantHorizonBackdrop();
    this.root.add(this.skyDome.mesh);
    this.root.add(this.horizonBackdrop.group);
    this.root.add(this.weather.group);
    this.root.add(this.vfx.group);
    this.root.add(this.crowds.group);

    this.hemiLight = new THREE.HemisphereLight("#84a8e0", "#2f2524", 0.95);

    this.keyLight = new THREE.DirectionalLight("#b8d6ff", 1.75);
    this.keyLight.position.set(-7, 16, 12);
    this.keyLight.castShadow = true;
    this.keyLight.shadow.mapSize.set(2048, 2048);
    this.keyLight.shadow.camera.near = 1;
    this.keyLight.shadow.camera.far = 36;
    this.keyLight.shadow.camera.left = -5.5;
    this.keyLight.shadow.camera.right = 5.5;
    this.keyLight.shadow.camera.top = 5.5;
    this.keyLight.shadow.camera.bottom = -5.5;
    this.keyLight.shadow.bias = -0.0006;
    this.keyLight.shadow.normalBias = 0.035;
    this.keyLight.shadow.radius = 3.5;
    this.keyLight.target = this.keyTarget;

    this.rimLight = new THREE.DirectionalLight("#ffbe70", 2.4);
    this.rimLight.position.set(8, 7, -8);
    this.rimLight.target = this.rimTarget;

    this.camFillLight = new THREE.PointLight("#c4dcff", 0.65, 14, 1.6);

    this.moonMesh = new THREE.Mesh(
      new THREE.SphereGeometry(1.15, 18, 18),
      new THREE.MeshBasicMaterial({ color: "#e8f2ff", fog: false })
    );
    this.moonMesh.position.set(4.5, 22, -55);

    this.root.add(
      this.hemiLight,
      this.keyLight,
      this.keyTarget,
      this.rimLight,
      this.rimTarget,
      this.camFillLight,
      this.moonMesh
    );
  }

  ensureDynamicPhotos(gl: THREE.WebGLRenderer, warmEnvMap?: THREE.Texture | null): void {
    if (this.polaroidsBaked) return;
    this.polaroidsBaked = true;
    const needsToddler = this.customProps.has("custom_polaroid_toddler");
    const needsNecklace = this.customProps.has("custom_polaroid_necklace");
    if (!needsToddler && !needsNecklace) return;

    const { toddlerPhoto, necklacePhoto } = bakePolaroidPhotos(gl, warmEnvMap);

    const p1 = this.customProps.get("custom_polaroid_toddler");
    if (p1) {
      const card = build3DPolaroidCard({
        photoTex: toddlerPhoto,
        timestamp: "DEC 25  00:01",
        width: 0.94,
        withBackCard: true,
      });
      card.position.set(0, 1.05, 0);
      card.rotation.x = -0.10;
      p1.group.add(card);
      const fill = new THREE.PointLight("#eef2ff", 0.55, 2.6, 1.8);
      fill.position.set(0, 1.25, 0.95);
      p1.group.add(fill);
    }

    const p2 = this.customProps.get("custom_polaroid_necklace");
    if (p2) {
      const card = build3DPolaroidCard({
        photoTex: necklacePhoto,
        timestamp: "",
        width: 0.88,
        withBackCard: false,
      });
      card.position.set(0, 1.18, 0);
      card.rotation.x = -0.06;
      p2.group.add(card);
      const fill = new THREE.PointLight("#fff0d6", 0.50, 2.6, 1.8);
      fill.position.set(0, 1.32, 0.95);
      p2.group.add(fill);
    }
  }

  update(
    frame: number,
    camera: THREE.PerspectiveCamera,
    scene: THREE.Scene,
    gl?: THREE.WebGLRenderer,
    hdriMaps?: Record<HdriEnvKind, THREE.Texture | null>
  ): WorldFrameOutput {
    if (gl) this.ensureDynamicPhotos(gl, hdriMaps?.warm ?? scene.environment);

    const fps = this.episode.fps || 30;
    const tSec = frame / fps;
    const idx = shotIndexAt(this.episode, frame);
    const rawShot = this.episode.shots[idx];
    const span = Math.max(1, rawShot.end_frame - rawShot.start_frame);
    const rawShotProg = clamp01((frame - rawShot.start_frame) / span);

    // Resolve dynamic mid-shot sub-cut beat for snappy 2.2-3.2s cinematic editing!
    const { effectiveShot: shot, beatProg } = resolveEffectiveBeat(rawShot, rawShotProg);

    const customArena = shot.custom_arena ? this.customArenas.get(shot.custom_arena) ?? null : null;
    for (const [sid, inst] of this.sets) {
      inst.group.visible = !customArena && sid === shot.set;
    }
    for (const [aid, inst] of this.customArenas) {
      inst.group.visible = Boolean(customArena && aid === customArena.id);
    }

    const hasWindowActor = shot.actors.some((a) => a.anchor === "window_outside");
    let activeAnchors: Record<string, Vec3>;
    let isIndoor = false;

    if (customArena) {
      customArena.update(tSec, shot.scene_state ?? {}, shot, beatProg);
      activeAnchors = customArena.anchors;
      isIndoor = customArena.isIndoor;
    } else {
      const activeSet = this.sets.get(shot.set) ?? this.sets.values().next().value!;
      activeSet.group.visible = true;
      activeSet.update(tSec, shot.scene_state ?? {}, this.episode.town_name, hasWindowActor);
      activeAnchors = activeSet.anchors;
      isIndoor = activeSet.isIndoor;
    }

    const moodId: MoodPresetId = shot.mood ?? this.episode.mood;
    const mood = MOOD_PRESETS[moodId];
    const hdriKind: HdriEnvKind =
      moodId === "overcast_liminal_day" || moodId === "sunrise_relief"
        ? "day"
        : moodId === "cozy_warm_unsettling" || moodId === "golden_hour_dread"
          ? "warm"
          : "night";

    if (hdriMaps && hdriMaps[hdriKind]) {
      scene.environment = hdriMaps[hdriKind];
    }

    const isBlackout = Boolean(shot.scene_state?.blackout);
    const blackoutMul = isBlackout ? 0.16 : 1.0;

    this.bgColor.set(isBlackout ? "#02040a" : mood.bg);
    scene.background = this.bgColor;
    this.skyDome.mat.uniforms.uTop.value.set(isBlackout ? "#010207" : mood.skyTop);
    this.skyDome.mat.uniforms.uHorizon.value.set(isBlackout ? "#070e1d" : mood.skyHorizon);
    this.skyDome.mat.uniforms.uCloudTint.value.set(isBlackout ? "#0d172e" : mood.skyHorizon);
    this.skyDome.mat.uniforms.uTime.value = tSec;
    this.skyDome.mat.uniforms.uStarStrength.value =
      isIndoor || isBlackout || moodId === "overcast_liminal_day" || moodId === "sunrise_relief"
        ? 0.0
        : moodId === "golden_hour_dread"
          ? 0.25
          : 0.85;

    const isMegaArena =
      !customArena &&
      (shot.set === "harbor_lighthouse_cliff" ||
        shot.set === "grand_town_plaza" ||
        shot.set === "cliffside_bridge_fog" ||
        shot.set === "midnight_cemetery_gates");

    this.horizonBackdrop.group.visible = !isIndoor;
    this.horizonBackdrop.oceanArcGroup.visible = shot.set !== "harbor_lighthouse_cliff";
    this.horizonBackdrop.mat.color
      .set(isBlackout ? "#030712" : mood.fogColor)
      .lerp(this.bgColor, isBlackout ? 0.65 : moodId === "overcast_liminal_day" || moodId === "sunrise_relief" ? 0.28 : 0.48);
    this.horizonBackdrop.lightsMat.opacity =
      isBlackout || moodId === "overcast_liminal_day" || moodId === "sunrise_relief" ? 0.0 : 0.72;

    this.fog.color.set(isBlackout ? "#040814" : mood.fogColor);
    this.fog.density = isIndoor ? mood.fogDensity * 0.42 : isMegaArena ? mood.fogDensity * 0.74 : mood.fogDensity;
    scene.fog = this.fog;
    // Rich HDRI environment intensity per lighting mood!
    const baseEnvInt =
      moodId === "overcast_liminal_day" || moodId === "sunrise_relief"
        ? 0.62
        : moodId === "cozy_warm_unsettling" || moodId === "golden_hour_dread"
          ? 0.40
          : moodId === "storm_blackout"
            ? 0.14
            : 0.28;
    scene.environmentIntensity = baseEnvInt * blackoutMul;

    this.hemiLight.color.set(mood.hemiSky);
    this.hemiLight.groundColor.set(mood.hemiGround);
    this.hemiLight.intensity = mood.hemiIntensity * blackoutMul;
    this.keyLight.color.set(mood.keyColor);
    this.keyLight.intensity = mood.keyIntensity * blackoutMul;
    this.rimLight.color.set(mood.rimColor);
    this.rimLight.intensity = mood.rimIntensity * (isBlackout ? 0.45 : 1.0);
    this.moonMesh.visible = mood.moonVisible && !isIndoor && !isBlackout;
    (this.moonMesh.material as THREE.MeshBasicMaterial).color.set(mood.moonColor);

    const activeWeather = shot.weather ?? this.episode.weather;
    this.weather.update(isIndoor && activeWeather !== "dust_motes" ? "dust_motes" : activeWeather, tSec);

    const flashProg = rawShot.scene_state?.camera_flash_prog;
    let flashAlpha = 0;
    if (flashProg !== undefined) {
      const dt = rawShotProg - flashProg;
      if (dt >= 0 && dt < 0.14) {
        flashAlpha = Math.pow(1 - dt / 0.14, 2.2);
      }
    }

    for (const inst of this.customProps.values()) {
      inst.group.visible = false;
    }
    const liveProps: LivePropAnchor[] = [];
    for (const placement of shot.extra_props ?? []) {
      const propInst = this.customProps.get(placement.asset_id);
      if (!propInst) continue;
      const base = resolveAnchor(placement.anchor, activeAnchors, [0, 0, -1.2]);
      const off = placement.offset ?? [0, 0, 0];
      const pPos: Vec3 = [base[0] + off[0], base[1] + off[1], base[2] + off[2]];
      propInst.group.visible = true;
      propInst.group.position.set(...pPos);
      propInst.group.rotation.set(0, THREE.MathUtils.degToRad(placement.rot_y_deg ?? 0), 0);
      propInst.group.scale.setScalar(placement.scale ?? 1.0);
      propInst.update(tSec, shot, beatProg);
      liveProps.push({
        assetId: placement.asset_id,
        pos: pPos,
        focusPos: [pPos[0], pPos[1] + propInst.focusY * (placement.scale ?? 1.0), pPos[2]],
      });
    }

    const visibleIds = new Set(shot.actors.map((a) => a.id));
    for (const [cid, rig] of this.actors) {
      rig.root.visible = visibleIds.has(cid);
    }

    const liveAnchors: LiveActorAnchor[] = [];
    for (const sa of shot.actors) {
      const rig = this.actors.get(sa.id);
      if (!rig) continue;

      let pos = resolveAnchor(sa.anchor, activeAnchors, [0, 0, 0]);
      if (sa.motion && (sa.motion.from_anchor || sa.motion.to_anchor)) {
        const fromP = resolveAnchor(sa.motion.from_anchor ?? sa.anchor, activeAnchors, pos);
        const toP = resolveAnchor(sa.motion.to_anchor ?? sa.anchor, activeAnchors, pos);
        const u = clamp01(
          (rawShotProg - sa.motion.start_prog) / Math.max(0.001, sa.motion.end_prog - sa.motion.start_prog)
        );
        pos = [lerp(fromP[0], toP[0], u), lerp(fromP[1], toP[1], u), lerp(fromP[2], toP[2], u)];
      }
      const off = sa.offset ?? [0, 0, 0];
      const worldPos: Vec3 = [pos[0] + off[0], pos[1] + off[1], pos[2] + off[2]];
      let facingDeg = sa.facing_deg ?? 0;
      const frontFacingCam =
        shot.camera !== "over_shoulder_doors" &&
        shot.camera !== "peek_pov" &&
        shot.camera !== "establishing_wide";
      if (frontFacingCam && Math.cos(THREE.MathUtils.degToRad(facingDeg)) < -0.15) {
        facingDeg = sa.id === shot.actors[0]?.id ? 14 : -18;
      }
      const facingRad = THREE.MathUtils.degToRad(facingDeg);

      rig.root.position.set(...worldPos);
      rig.root.rotation.set(0, facingRad, 0);

      const isNarratorVoice = shot.voice === "narrator" || shot.voice === "narrator_female";
      const isSpeaking =
        !isNarratorVoice &&
        (shot.speaker_id ? shot.speaker_id === sa.id : rig.def.role === shot.voice);

      rig.update({
        pose: sa.pose,
        expression: sa.expression,
        heldProp: sa.held_prop,
        accessoryOverride: sa.accessory_override,
        headYawDeg: sa.head_yaw_deg ?? 0,
        headPitchDeg: sa.head_pitch_deg ?? 0,
        tSec,
        shotProg: beatProg,
        isSpeaking,
        flashBurst: flashAlpha,
      });

      liveAnchors.push({
        id: sa.id,
        pos: worldPos,
        headPos: rig.getHeadWorldPos(),
        rightWristPos: rig.getRightWristWorldPos(),
        scale: rig.def.scale,
        facingRad,
      });
    }

    const camState = computeShotCamera(shot, beatProg, tSec, liveAnchors, activeAnchors, liveProps, isIndoor);
    const crowdSpec = shot.crowd;
    if (crowdSpec && crowdSpec.count > 0) {
      const crowdCenter = resolveAnchor(crowdSpec.center ?? "center", activeAnchors, [0, 0, -1.5]);
      const focusForCrowd: Vec3 = liveAnchors.find((a) => a.scale > 2.0)?.headPos ?? camState.focusTarget;
      this.crowds.update(crowdSpec, crowdCenter, focusForCrowd, tSec, beatProg, flashAlpha);
    } else {
      this.crowds.hideAll();
    }

    const { beatPulse, energy: audioEnergy } = sampleAudioSync(this.episode.audio_sync, frame, fps);
    const vfxActors: VfxLiveActor[] = liveAnchors.map((a) => ({
      id: a.id,
      role: this.actors.get(a.id)?.def.role ?? "male",
      pos: a.pos,
      headPos: a.headPos,
      scale: a.scale,
    }));
    const vfxOut = this.vfx.update(
      frame,
      tSec,
      beatPulse,
      audioEnergy,
      shot,
      moodId,
      activeWeather,
      vfxActors,
      isIndoor
    );
    const combinedFlash = Math.min(1.0, flashAlpha + vfxOut.lightningFlash * 0.32);

    // Subtle deterministic beat-synced micro-recoil only on intense shots / Act 3+
    const recoilGate = (shot.shake_strength ?? 0) > 0 || shot.act >= 3 ? 1 : 0;
    const beatRecoil = recoilGate * beatPulse * audioEnergy * 0.032;
    const rx = beatRecoil > 0 ? Math.sin(frame * 1.7 + 0.5) * beatRecoil : 0;
    const ry = beatRecoil > 0 ? Math.cos(frame * 2.3 + 1.1) * beatRecoil * 0.75 : 0;

    camera.fov = camState.fov;
    camera.position.set(camState.pos[0] + rx, camState.pos[1] + ry, camState.pos[2]);
    camera.lookAt(...camState.look);
    if (Math.abs(camState.rollRad) > 0.0001) {
      camera.rotateZ(camState.rollRad);
    }
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();

    const maxActorScale = liveAnchors.reduce((m, a) => Math.max(m, a.scale), 1.0);
    const shadowHalf =
      maxActorScale > 2.2
        ? Math.min(34, maxActorScale * 3.2)
        : crowdSpec && crowdSpec.count > 0
          ? 14
          : 5.5;
    if (Math.abs(this.keyLight.shadow.camera.right - shadowHalf) > 0.25) {
      this.keyLight.shadow.camera.left = -shadowHalf;
      this.keyLight.shadow.camera.right = shadowHalf;
      this.keyLight.shadow.camera.top = shadowHalf;
      this.keyLight.shadow.camera.bottom = -shadowHalf;
      this.keyLight.shadow.camera.far = Math.max(36, shadowHalf * 4.5);
      this.keyLight.shadow.camera.updateProjectionMatrix();
    }

    const [tx, ty, tz] = camState.focusTarget;
    const keyScaleMul = maxActorScale > 2.2 ? Math.min(3.5, maxActorScale * 0.45) : 1.0;
    this.keyTarget.position.set(tx, ty, tz);
    this.keyLight.position.set(
      tx + mood.keyPos[0] * keyScaleMul,
      ty + mood.keyPos[1] * keyScaleMul,
      tz + mood.keyPos[2] * keyScaleMul
    );
    this.rimTarget.position.set(tx, ty, tz);
    this.rimLight.position.set(tx + mood.rimPos[0], ty + mood.rimPos[1], tz + mood.rimPos[2]);

    this.camFillLight.position.set(camState.pos[0], camState.pos[1] + 0.35, camState.pos[2]);
    this.camFillLight.color.set(mood.keyColor);
    this.camFillLight.intensity = moodId === "overcast_liminal_day" ? 0.92 : 0.68;

    const focusDistance =
      camState.focusDistOverride ??
      Math.hypot(
        camState.pos[0] - camState.look[0],
        camState.pos[1] - camState.look[1],
        camState.pos[2] - camState.look[2]
      );
    const shockPulse = Math.max(
      combinedFlash,
      moodId === "blood_red_reveal" ? 0.35 : 0,
      shot.camera === "twist_snap_zoom" ? Math.max(0, 1 - beatProg * 2.2) * 0.85 : 0,
      beatPulse * audioEnergy * 0.25
    );

    return {
      mood,
      moodId,
      hdriKind,
      flashAlpha: combinedFlash,
      cameraType: shot.camera,
      focusTarget: camState.look,
      focusDistance,
      shockPulse,
      beatPulse,
      audioEnergy,
    };
  }

  dispose(): void {
    this.weather.dispose();
    this.vfx.dispose();
    this.skyDome.mesh.geometry.dispose();
    this.skyDome.mat.dispose();
    for (const geo of this.horizonBackdrop.geometries) geo.dispose();
    this.horizonBackdrop.mat.dispose();
    this.horizonBackdrop.lightsMat.dispose();
  }
}
