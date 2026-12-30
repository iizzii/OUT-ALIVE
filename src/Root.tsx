import React from "react";
import { Composition } from "remotion";
import { TownStage } from "./engine/post/TownStage";
import { TownEpisodeSchema, type TownEpisode } from "./schema/town_episode.schema";
import rawEpisode from "./data/episode.json";

const activeEpisode: TownEpisode = TownEpisodeSchema.parse(rawEpisode);

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="TownShort"
      component={TownStage}
      durationInFrames={activeEpisode.duration_frames}
      fps={activeEpisode.fps}
      width={1080}
      height={1920}
      defaultProps={{ episode: activeEpisode }}
    />
  );
};
