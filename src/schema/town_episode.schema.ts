import { z } from "zod";

export const TownSetSchema = z.enum([
  "suburban_night_street",
  "ceremony_two_doors",
  "living_room_midnight",
  "bedroom_window_midnight",
  "town_square_fog",
  "school_corridor",
  "dark_woods_edge",
  "harbor_lighthouse_cliff",
  "grand_town_plaza",
  "cliffside_bridge_fog",
  "midnight_cemetery_gates",
]);
export type TownSetId = z.infer<typeof TownSetSchema>;

export const MoodPresetSchema = z.enum([
  "sodium_fog_night",
  "moonlight_dread",
  "cozy_warm_unsettling",
  "blood_red_reveal",
  "overcast_liminal_day",
  "christmas_midnight_snow",
  "fluorescent_flicker",
  "golden_hour_dread",
  "storm_blackout",
  "sunrise_relief",
]);
export type MoodPresetId = z.infer<typeof MoodPresetSchema>;

export const WeatherSchema = z.enum([
  "none",
  "snow",
  "rain",
  "fog_wisps",
  "ash_embers",
  "dust_motes",
]);
export type WeatherType = z.infer<typeof WeatherSchema>;

export const VoiceRoleSchema = z.enum([
  "narrator",
  "narrator_female",
  "boy",
  "girl",
  "kid",
  "male",
  "female",
  "dad",
  "mom",
  "parent",
  "elder",
  "elder_female",
  "stranger",
  "ghost",
  "entity",
  "giant",
]);
export type VoiceRole = z.infer<typeof VoiceRoleSchema>;

export const CharacterGenderSchema = z.enum(["male", "female", "neutral"]);
export type CharacterGender = z.infer<typeof CharacterGenderSchema>;

export const CharacterAgeSchema = z.enum(["kid", "teen", "adult", "elder", "supernatural"]);
export type CharacterAge = z.infer<typeof CharacterAgeSchema>;

export const CrowdBehaviorSchema = z.enum([
  "stroll",
  "watch_freeze",
  "flee_panic",
  "gather_plaza",
  "chase_active",
  "huddle_fear",
  "silhouettes",
]);
export type CrowdBehavior = z.infer<typeof CrowdBehaviorSchema>;

export const FaceExpressionSchema = z.enum([
  "deadpan",
  "uneasy",
  "wide_eyed_dread",
  "eerie_smile",
  "hollow_shadow",
  "shocked",
  "crying",
  "suspicious",
  "sleeping",
  "blank_doorman",
  "unsettling_santa",
  "skeletal_santa",
]);
export type FaceExpression = z.infer<typeof FaceExpressionSchema>;

export const OutfitSchema = z.enum([
  "kid_hoodie",
  "pajamas_robe",
  "winter_coat",
  "doorman_trench",
  "santa_dark_coat",
  "town_resident",
  "school_uniform",
  "nightgown",
  "detective_coat",
  "shadow_figure",
]);
export type OutfitId = z.infer<typeof OutfitSchema>;

export const HairSchema = z.enum([
  "messy_boy",
  "parted_short",
  "bob_cut",
  "ponytail",
  "curly_mop",
  "long_dark",
  "bald",
]);
export type HairId = z.infer<typeof HairSchema>;

export const HatSchema = z.enum([
  "none",
  "beanie",
  "hood_up",
  "doorman_tophat",
  "doorman_fedora",
  "santa_hat",
  "cap",
  "winter_ushanka",
]);
export type HatId = z.infer<typeof HatSchema>;

export const AccessorySchema = z.enum([
  "none",
  "red_ribbon",
  "backpack",
  "scarf",
  "glowing_badge",
]);
export type AccessoryId = z.infer<typeof AccessorySchema>;

export const HeldPropSchema = z.enum([
  "none",
  "flashlight",
  "polaroid_camera",
  "lantern",
  "key",
  "phone_glow",
  "note_paper",
  "gift_box",
  "red_ribbon_coil",
]);
export type HeldPropId = z.infer<typeof HeldPropSchema>;

export const ActorPoseSchema = z.enum([
  "idle_breathe",
  "walk",
  "run_panic",
  "hide_crouch",
  "peek_lean",
  "open_door",
  "reach_hand",
  "freeze_stiff",
  "point_tremble",
  "look_back",
  "kneel_inspect",
  "tower_loom",
  "turn_slowly",
  "wave_eerie",
  "sit_edge",
  "snap_photo",
]);
export type ActorPose = z.infer<typeof ActorPoseSchema>;

export const ShotCameraSchema = z.enum([
  "establishing_wide",
  "medium_narrator",
  "closeup_dread",
  "low_angle_loom",
  "over_shoulder_doors",
  "peek_pov",
  "two_shot_confrontation",
  "twist_snap_zoom",
  "tracking_walk",
  "detail_prop",
  "slow_orbit_reveal",
  "vertigo_dolly",
  "aerial_vista",
  "colossus_low_angle",
  "crowd_pan_wide",
]);
export type ShotCameraType = z.infer<typeof ShotCameraSchema>;

export const MusicBedSchema = z.enum([
  "eerie_music_box",
  "midnight_drone",
  "ticking_dread",
  "winter_hollow",
  "liminal_piano",
]);
export type MusicBedId = z.infer<typeof MusicBedSchema>;

export const FilmStyleSchema = z.enum([
  "cinema_3d",
  "vhs_found_footage",
  "security_cam_cctv",
  "analog_horror_35mm",
  "noir_thriller",
]);
export type FilmStyleId = z.infer<typeof FilmStyleSchema>;

export const AudioSyncSchema = z.object({
  bpm: z.number().default(90),
  beat_frames: z.array(z.number().int().nonnegative()).default([]),
  energy_hz: z.number().default(10),
  energy_curve: z.array(z.number().min(0).max(1)).default([]),
});
export type AudioSyncData = z.infer<typeof AudioSyncSchema>;

export const SfxTypeSchema = z.enum([
  "none",
  "door_creak",
  "midnight_chime",
  "heavy_knock",
  "sub_boom",
  "heartbeat",
  "footsteps_snow",
  "camera_shutter",
  "whisper_wind",
  "ribbon_snap",
  "static_glitch",
  "gasp_sting",
  "clock_tick",
]);
export type SfxType = z.infer<typeof SfxTypeSchema>;

export const Vec3Schema = z.tuple([z.number(), z.number(), z.number()]);
export type Vec3 = z.infer<typeof Vec3Schema>;

export const CharacterDefSchema = z.object({
  id: z.string().min(1),
  name: z.string().min(1),
  role: VoiceRoleSchema.default("boy"),
  gender: CharacterGenderSchema.optional(),
  age_group: CharacterAgeSchema.optional(),
  skin_color: z.string().default("#f1c7a5"),
  shirt_color: z.string().default("#2c4a70"),
  pants_color: z.string().default("#1e2530"),
  accent_color: z.string().default("#c82834"),
  hair_color: z.string().default("#2b1e16"),
  outfit: OutfitSchema.default("kid_hoodie"),
  hair: HairSchema.default("messy_boy"),
  hat: HatSchema.default("none"),
  accessory: AccessorySchema.default("none"),
  scale: z.number().min(0.6).max(14.0).default(0.86),
});
export type CharacterDef = z.infer<typeof CharacterDefSchema>;

export const ActorMotionSchema = z.object({
  from_anchor: z.union([z.string(), Vec3Schema]).optional(),
  to_anchor: z.union([z.string(), Vec3Schema]).optional(),
  start_prog: z.number().min(0).max(1).default(0),
  end_prog: z.number().min(0).max(1).default(1),
  speed: z.number().min(0.2).max(4).default(1.0),
});
export type ActorMotion = z.infer<typeof ActorMotionSchema>;

export const ShotActorSchema = z.object({
  id: z.string().min(1),
  anchor: z.union([z.string(), Vec3Schema]).default("center"),
  offset: Vec3Schema.default([0, 0, 0]),
  facing_deg: z.number().default(0), // 0 = faces +Z (towards default camera)
  head_yaw_deg: z.number().default(0),
  head_pitch_deg: z.number().default(0),
  pose: ActorPoseSchema.default("idle_breathe"),
  expression: FaceExpressionSchema.default("deadpan"),
  held_prop: HeldPropSchema.default("none"),
  accessory_override: AccessorySchema.optional(),
  motion: ActorMotionSchema.optional(),
});
export type ShotActor = z.infer<typeof ShotActorSchema>;

export const WordTimingSchema = z.object({
  word: z.string(),
  start_frame: z.number().int().nonnegative(),
  end_frame: z.number().int().nonnegative(),
});
export type WordTiming = z.infer<typeof WordTimingSchema>;

export const SceneStateSchema = z.object({
  red_door_open: z.number().min(0).max(1).default(0),
  grey_door_open: z.number().min(0).max(1).default(0),
  front_door_open: z.number().min(0).max(1).default(0),
  window_glow: z.number().min(0).max(2).default(1),
  lamp_flicker: z.boolean().default(false),
  clock_time: z.string().default("11:59"),
  sign_text: z.string().optional(),
  camera_flash_prog: z.number().min(0).max(1).optional(),
  reveal_shadow_outside: z.boolean().default(false),
  searchlight_on: z.boolean().default(true),
  blackout: z.boolean().default(false),
});
export type SceneState = z.infer<typeof SceneStateSchema>;

export const ExtraPropPlacementSchema = z.object({
  asset_id: z.string().min(1),
  anchor: z.union([z.string(), Vec3Schema]).default("center"),
  offset: Vec3Schema.default([0, 0, 0]),
  scale: z.number().min(0.2).max(5).default(1.0),
  rot_y_deg: z.number().default(0),
});
export type ExtraPropPlacement = z.infer<typeof ExtraPropPlacementSchema>;

export const ShotCrowdSchema = z.object({
  count: z.number().int().min(0).max(24).default(0),
  behavior: CrowdBehaviorSchema.default("stroll"),
  center: z.union([z.string(), Vec3Schema]).default("center"),
  spread_x: z.number().min(1.5).max(30).default(6.5),
  spread_z: z.number().min(1.5).max(30).default(6.0),
  facing_deg: z.number().default(0),
  seed: z.number().int().default(17),
  expression: FaceExpressionSchema.optional(),
  held_prop: HeldPropSchema.optional(),
});
export type ShotCrowd = z.infer<typeof ShotCrowdSchema>;

export const ShotSubCutSchema = z.object({
  at_prog: z.number().min(0.05).max(0.95),
  camera: ShotCameraSchema,
  focus_actor: z.string().optional(),
  focus_anchor: z.union([z.string(), Vec3Schema]).optional(),
  dolly_strength: z.number().min(-0.4).max(0.5).optional(),
  dutch_deg: z.number().min(-18).max(18).optional(),
  shake_strength: z.number().min(0).max(1).optional(),
  mood: MoodPresetSchema.optional(),
  actors: z.array(ShotActorSchema).optional(),
  extra_props: z.array(ExtraPropPlacementSchema).optional(),
  crowd: ShotCrowdSchema.optional(),
});
export type ShotSubCut = z.infer<typeof ShotSubCutSchema>;

export const ShotSchema = z.object({
  id: z.string().min(1),
  act: z.number().int().min(1).max(5).default(1),
  set: TownSetSchema.default("suburban_night_street"),
  custom_arena: z.string().optional(),
  mood: MoodPresetSchema.optional(),
  weather: WeatherSchema.optional(),
  start_frame: z.number().int().nonnegative(),
  end_frame: z.number().int().nonnegative(),
  voice: VoiceRoleSchema.default("narrator"),
  speaker_id: z.string().optional(),
  text: z.string().min(1),
  emphasis_words: z.array(z.string()).default([]),
  words: z.array(WordTimingSchema).default([]),
  camera: ShotCameraSchema.default("medium_narrator"),
  focus_actor: z.string().optional(),
  focus_anchor: z.union([z.string(), Vec3Schema]).optional(),
  dolly_strength: z.number().min(-0.4).max(0.5).default(0.14),
  dutch_deg: z.number().min(-18).max(18).default(0),
  shake_strength: z.number().min(0).max(1).default(0),
  sfx: SfxTypeSchema.default("none"),
  sfx_at_prog: z.number().min(0).max(1).default(0.1),
  scene_state: SceneStateSchema.default({}),
  actors: z.array(ShotActorSchema).default([]),
  extra_props: z.array(ExtraPropPlacementSchema).default([]),
  crowd: ShotCrowdSchema.optional(),
  sub_cuts: z.array(ShotSubCutSchema).default([]),
});
export type Shot = z.infer<typeof ShotSchema>;

export const TownEpisodeSchema = z.object({
  id: z.string().min(1),
  title: z.string().min(1),
  town_name: z.string().default("Hollow Creek"),
  rule_hook: z.string().min(1),
  format: z.enum(["punchy", "epic"]).default("punchy"),
  fps: z.number().int().default(30),
  duration_frames: z.number().int().positive(),
  mood: MoodPresetSchema.default("sodium_fog_night"),
  weather: WeatherSchema.default("fog_wisps"),
  music_bed: MusicBedSchema.default("eerie_music_box"),
  film_style: FilmStyleSchema.default("cinema_3d"),
  audio_sync: AudioSyncSchema.optional(),
  audio_file: z.string().optional(),
  youtube_title: z.string().optional(),
  youtube_description: z.string().optional(),
  instagram_caption: z.string().optional(),
  pinned_comment: z.string().optional(),
  youtube_tags: z.array(z.string()).default([]),
  custom_arenas: z.record(z.any()).optional(),
  custom_assets: z.record(z.any()).optional(),
  characters: z.array(CharacterDefSchema).min(1),
  shots: z.array(ShotSchema).min(1),
});
export type TownEpisode = z.infer<typeof TownEpisodeSchema>;
