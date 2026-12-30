import type { MoodPresetId } from "../../schema/town_episode.schema";

export interface MoodConfig {
  bg: string;
  skyTop: string;
  skyHorizon: string;
  fogColor: string;
  fogDensity: number;
  hemiSky: string;
  hemiGround: string;
  hemiIntensity: number;
  keyColor: string;
  keyIntensity: number;
  keyPos: [number, number, number];
  rimColor: string;
  rimIntensity: number;
  rimPos: [number, number, number];
  moonVisible: boolean;
  moonColor: string;
  bloomIntensity: number;
  vignetteDarkness: number;
  exposure: number;
}

/**
 * Authentic Viral Cool-vs-Warm Roblox Horror Lighting Presets (B > R cool cobalt shadows
 * matching all 3 viral reference Shorts, carved by crisp dramatic warm pools & rim lights!).
 */
export const MOOD_PRESETS: Record<MoodPresetId, MoodConfig> = {
  sodium_fog_night: {
    bg: "#08142e",
    skyTop: "#050d24",
    skyHorizon: "#1e3d75",
    fogColor: "#132954",
    fogDensity: 0.015,
    hemiSky: "#5f94eb",
    hemiGround: "#151a2e",
    hemiIntensity: 0.44,
    keyColor: "#b8d6ff",
    keyIntensity: 1.75,
    keyPos: [-6, 14, 10],
    rimColor: "#ffba63",
    rimIntensity: 2.35,
    rimPos: [6, 6, -7],
    moonVisible: true,
    moonColor: "#f0f6ff",
    bloomIntensity: 0.38,
    vignetteDarkness: 0.40,
    exposure: 1.05,
  },
  moonlight_dread: {
    bg: "#060e26",
    skyTop: "#03081a",
    skyHorizon: "#152f66",
    fogColor: "#0e2047",
    fogDensity: 0.017,
    hemiSky: "#578ae6",
    hemiGround: "#0f1529",
    hemiIntensity: 0.36,
    keyColor: "#9cc4ff",
    keyIntensity: 1.55,
    keyPos: [-5, 13, 9],
    rimColor: "#58b0ff",
    rimIntensity: 2.75,
    rimPos: [6, 6, -8],
    moonVisible: true,
    moonColor: "#e4f0ff",
    bloomIntensity: 0.38,
    vignetteDarkness: 0.46,
    exposure: 1.02,
  },
  cozy_warm_unsettling: {
    bg: "#091026",
    skyTop: "#060a1c",
    skyHorizon: "#192d59",
    fogColor: "#111e3d",
    fogDensity: 0.012,
    hemiSky: "#6b93d6",
    hemiGround: "#1d1824",
    hemiIntensity: 0.42,
    keyColor: "#bfd8ff",
    keyIntensity: 1.55,
    keyPos: [-5, 10, 8],
    rimColor: "#ffba6b",
    rimIntensity: 3.15,
    rimPos: [4.5, 5.2, -5.0],
    moonVisible: true,
    moonColor: "#d8e8ff",
    bloomIntensity: 0.38,
    vignetteDarkness: 0.42,
    exposure: 1.04,
  },
  blood_red_reveal: {
    bg: "#0e0614",
    skyTop: "#06020b",
    skyHorizon: "#360d24",
    fogColor: "#1e0817",
    fogDensity: 0.017,
    hemiSky: "#7a5e8f",
    hemiGround: "#160912",
    hemiIntensity: 0.34,
    keyColor: "#dbe2f8",
    keyIntensity: 1.55,
    keyPos: [-4, 11, 9],
    rimColor: "#ff3348",
    rimIntensity: 3.95,
    rimPos: [4.5, 5.5, -6],
    moonVisible: true,
    moonColor: "#ff9ea6",
    bloomIntensity: 0.56,
    vignetteDarkness: 0.48,
    exposure: 1.04,
  },
  overcast_liminal_day: {
    // Crisp bright winter morning sunlight (clear day/night contrast after horror midnight!)
    bg: "#7eb4eb",
    skyTop: "#4688d6",
    skyHorizon: "#e4eef9",
    fogColor: "#c8ddf2",
    fogDensity: 0.009,
    hemiSky: "#d8ebff",
    hemiGround: "#6c7c94",
    hemiIntensity: 0.98,
    keyColor: "#fff5e4",
    keyIntensity: 2.15,
    keyPos: [7, 15, 10],
    rimColor: "#85c2ff",
    rimIntensity: 1.75,
    rimPos: [-7, 7, -8],
    moonVisible: false,
    moonColor: "#ffffff",
    bloomIntensity: 0.24,
    vignetteDarkness: 0.24,
    exposure: 1.06,
  },
  christmas_midnight_snow: {
    bg: "#071436",
    skyTop: "#040c26",
    skyHorizon: "#1c4385",
    fogColor: "#142e66",
    fogDensity: 0.015,
    hemiSky: "#68a2ff",
    hemiGround: "#192440",
    hemiIntensity: 0.48,
    keyColor: "#b8d8ff",
    keyIntensity: 1.75,
    keyPos: [-6, 14, 10],
    rimColor: "#ffba63",
    rimIntensity: 2.35,
    rimPos: [6, 6, -6],
    moonVisible: true,
    moonColor: "#f2f8ff",
    bloomIntensity: 0.40,
    vignetteDarkness: 0.38,
    exposure: 1.06,
  },
  fluorescent_flicker: {
    bg: "#091722",
    skyTop: "#050d14",
    skyHorizon: "#163042",
    fogColor: "#102430",
    fogDensity: 0.016,
    hemiSky: "#6daec2",
    hemiGround: "#161f29",
    hemiIntensity: 0.42,
    keyColor: "#cceeff",
    keyIntensity: 1.45,
    keyPos: [0, 9, 8],
    rimColor: "#ff4054",
    rimIntensity: 2.35,
    rimPos: [0, 5, -9],
    moonVisible: false,
    moonColor: "#ffffff",
    bloomIntensity: 0.38,
    vignetteDarkness: 0.42,
    exposure: 1.04,
  },
};
