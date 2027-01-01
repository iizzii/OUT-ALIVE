import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import {
  AbsoluteFill,
  Audio,
  continueRender,
  delayRender,
  getInputProps,
  staticFile,
  useCurrentFrame,
} from "remotion";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { EffectComposer } from "@react-three/postprocessing";
import {
  BlendFunction,
  BloomEffect,
  ChromaticAberrationEffect,
  DepthOfFieldEffect,
  EffectComposer as PostComposer,
  NoiseEffect,
  ToneMappingEffect,
  ToneMappingMode,
  VignetteEffect,
} from "postprocessing";
import { TownWorld } from "../worlds/TownWorld";
import {
  buildHdriPmremMaps,
  preloadAllGlbModels,
  type HdriEnvKind,
} from "../worlds/glbLoader";
import { CaptionsOverlay } from "../CaptionsOverlay";
import { FilmStyleOverlay } from "./FilmStyleOverlay";
import { TownEpisodeSchema, type TownEpisode } from "../../schema/town_episode.schema";

const makeBloom = () =>
  new BloomEffect({
    blendFunction: BlendFunction.ADD,
    intensity: 0.54,
    luminanceThreshold: 0.84,
    luminanceSmoothing: 0.42,
    mipmapBlur: true,
    levels: 7,
    radius: 0.70,
  });

const InnerScene: React.FC<{
  episode: TownEpisode;
  onFrameFx: (alpha: number, beatPulse: number) => void;
}> = ({ episode, onFrameFx }) => {
  const f = useCurrentFrame();
  const { camera, scene, gl, size } = useThree();
  const composerRef = useRef<PostComposer | null>(null);
  const sizedRef = useRef<string>("");
  const hdriMapsRef = useRef<Record<HdriEnvKind, THREE.Texture | null>>({
    night: null,
    warm: null,
    day: null,
  });
  const world = useMemo(() => new TownWorld(episode), [episode]);

  // Build real 360-deg PolyHaven HDRI PMREM IBL cubemaps (night / warm / day) with RoomEnvironment fallback!
  useEffect(() => {
    const maps = buildHdriPmremMaps(gl);
    let fallback: THREE.Texture | null = null;
    if (!maps.night && !maps.warm && !maps.day) {
      const pmrem = new THREE.PMREMGenerator(gl);
      fallback = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
      pmrem.dispose();
      maps.night = fallback;
      maps.warm = fallback;
      maps.day = fallback;
    }
    hdriMapsRef.current = maps;
    scene.environment = maps.night ?? maps.warm ?? maps.day;
    scene.environmentIntensity = 0.30;
    return () => {
      scene.environment = null;
      const seen = new Set<THREE.Texture>();
      for (const tex of [maps.night, maps.warm, maps.day, fallback]) {
        if (tex && !seen.has(tex)) {
          seen.add(tex);
          tex.dispose();
        }
      }
    };
  }, [gl, scene]);

  const fx = useMemo(
    () => ({
      dof: new DepthOfFieldEffect(camera as THREE.PerspectiveCamera, {
        worldFocusDistance: 3.5,
        worldFocusRange: 2.6,
        bokehScale: 1.8,
        resolutionScale: 0.5,
      }),
      bloom: makeBloom(),
      ca: new ChromaticAberrationEffect({
        offset: new THREE.Vector2(0, 0),
        radialModulation: true,
        modulationOffset: 0.35,
      }),
      vignette: new VignetteEffect({
        eskil: false,
        offset: 0.30,
        darkness: 0.38,
      }),
      noise: new NoiseEffect({
        blendFunction: BlendFunction.SOFT_LIGHT,
        premultiply: true,
      }),
      tone: new ToneMappingEffect({ mode: ToneMappingMode.ACES_FILMIC }),
    }),
    [camera]
  );

  useEffect(() => {
    fx.noise.blendMode.opacity.value = 0.040;
    return () => {
      world.dispose();
    };
  }, [fx, world]);

  const swGl = isSoftwareGl();
  const post = useMemo(
    () =>
      swGl ? (
        <EffectComposer ref={composerRef} enabled={false} multisampling={0}>
          <primitive object={fx.bloom} dispose={null} />
          <primitive object={fx.ca} dispose={null} />
          <primitive object={fx.vignette} dispose={null} />
          <primitive object={fx.noise} dispose={null} />
          <primitive object={fx.tone} dispose={null} />
        </EffectComposer>
      ) : (
        <EffectComposer ref={composerRef} enabled={false} multisampling={8}>
          <primitive object={fx.dof} dispose={null} />
          <primitive object={fx.bloom} dispose={null} />
          <primitive object={fx.ca} dispose={null} />
          <primitive object={fx.vignette} dispose={null} />
          <primitive object={fx.noise} dispose={null} />
          <primitive object={fx.tone} dispose={null} />
        </EffectComposer>
      ),
    [fx, swGl]
  );

  useLayoutEffect(() => {
    const handle = delayRender(`town-webgl-frame-${f}`);
    let cancelled = false;

    const cam = camera as THREE.PerspectiveCamera;
    const out = world.update(f, cam, scene, gl, hdriMapsRef.current);
    onFrameFx(out.flashAlpha, out.beatPulse);

    // Cinema Depth-of-Field Bokeh locked dynamically onto the active hero / prop!
    const isMacro = out.cameraType === "detail_prop";
    const isClose =
      out.cameraType === "closeup_dread" ||
      out.cameraType === "twist_snap_zoom" ||
      out.cameraType === "low_angle_loom";
    const isWide =
      out.cameraType === "establishing_wide" ||
      out.cameraType === "two_shot_confrontation";
    const isRackFocus = out.cameraType === "over_shoulder_doors";

    fx.dof.cocMaterial.worldFocusDistance = Math.max(0.8, out.focusDistance);
    fx.dof.cocMaterial.worldFocusRange = isMacro ? 1.4 : isClose ? 2.4 : isRackFocus ? 3.0 : 4.2;
    fx.dof.bokehScale = isWide ? 0.0 : isMacro ? 2.4 : isClose ? 1.85 : isRackFocus ? 1.35 : 0.95;

    // Subtle film-style + horror Chromatic Aberration / grain / vignette tuning + audio beat bloom pulse
    const fStyle = episode.film_style ?? "cinema_3d";
    const baseCa = fStyle === "vhs_found_footage" ? 0.0014 : fStyle === "analog_horror_35mm" ? 0.0007 : 0;
    const caAmt = baseCa + out.shockPulse * 0.0024;
    fx.ca.offset.set(caAmt, caAmt * 0.5);

    fx.noise.blendMode.opacity.value =
      fStyle === "vhs_found_footage" ? 0.095 : fStyle === "analog_horror_35mm" ? 0.085 : 0.040;
    fx.bloom.intensity = out.mood.bloomIntensity + out.beatPulse * out.audioEnergy * 0.14;
    fx.vignette.darkness =
      out.mood.vignetteDarkness + (fStyle === "analog_horror_35mm" || fStyle === "noir_thriller" ? 0.12 : 0);
    gl.toneMappingExposure = out.mood.exposure;

    const composer = composerRef.current;
    if (composer) {
      const sizeKey = `${size.width}x${size.height}`;
      if (sizedRef.current !== sizeKey) {
        composer.setSize(size.width, size.height);
        sizedRef.current = sizeKey;
      }
      const prevAutoClear = gl.autoClear;
      gl.autoClear = true;
      gl.shadowMap.needsUpdate = true;
      composer.render(1 / episode.fps);
      gl.autoClear = prevAutoClear;
      gl.getContext().finish();
    }

    const rafId = requestAnimationFrame(() => {
      if (!cancelled) continueRender(handle);
    });
    return () => {
      cancelled = true;
      cancelAnimationFrame(rafId);
      continueRender(handle);
    };
  }, [f, camera, scene, gl, size.width, size.height, world, fx, episode.fps, episode.film_style, onFrameFx]);

  return (
    <>
      <primitive object={world.root} dispose={null} />
      {post}
    </>
  );
};

const dprOverride = () => (getInputProps() as { post?: { dpr?: number; gl?: string } }).post?.dpr;
const isSoftwareGl = () => (getInputProps() as { post?: { gl?: string } }).post?.gl === "swangle";

export const TownStage: React.FC<{ episode: TownEpisode }> = ({ episode: rawEpisode }) => {
  const episode = useMemo(() => TownEpisodeSchema.parse(rawEpisode), [rawEpisode]);
  const dpr = dprOverride();
  const [flashAlpha, setFlashAlpha] = useState(0);
  const [beatPulse, setBeatPulse] = useState(0);
  const [modelsReady, setModelsReady] = useState(false);

  const handleFrameFx = useCallback((alpha: number, beat: number) => {
    setFlashAlpha((prev) => (Math.abs(prev - alpha) > 0.002 ? alpha : prev));
    setBeatPulse((prev) => (Math.abs(prev - beat) > 0.005 ? beat : prev));
  }, []);

  // Preload all CC0 KayKit + Kenney 3D assets, PBR wood maps & PolyHaven 360 HDRIs once before mounting!
  useEffect(() => {
    const handle = delayRender("preload-glb-models");
    let mounted = true;
    preloadAllGlbModels().finally(() => {
      if (mounted) setModelsReady(true);
      continueRender(handle);
    });
    return () => {
      mounted = false;
      continueRender(handle);
    };
  }, []);

  const publicAudio =
    episode.audio_file && (episode.audio_file.startsWith("audio/") || episode.audio_file.startsWith("assets/"))
      ? staticFile(episode.audio_file)
      : null;

  return (
    <AbsoluteFill style={{ background: "#08142e" }}>
      <ThreeCanvas
        width={1080}
        height={1920}
        frameloop="demand"
        {...(dpr ? { dpr } : {})}
        shadows="soft"
        gl={{
          antialias: false,
          stencil: false,
          preserveDrawingBuffer: true,
          powerPreference: "high-performance",
          toneMappingExposure: 1.08,
        }}
        camera={{ fov: 40, near: 0.15, far: 300 }}
      >
        {modelsReady ? <InnerScene episode={episode} onFrameFx={handleFrameFx} /> : null}
      </ThreeCanvas>

      {flashAlpha > 0.01 ? (
        <AbsoluteFill
          style={{
            background: "#ffffff",
            opacity: flashAlpha * 0.78,
            pointerEvents: "none",
          }}
        />
      ) : null}

      <FilmStyleOverlay
        styleId={episode.film_style}
        townName={episode.town_name}
        beatPulse={beatPulse}
      />

      <CaptionsOverlay episode={episode} />
      {publicAudio ? <Audio src={publicAudio} /> : null}
    </AbsoluteFill>
  );
};
