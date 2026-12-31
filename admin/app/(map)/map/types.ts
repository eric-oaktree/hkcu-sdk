export interface MapNode {
  id: string;
  owner: string;
  controller: string;
  terrain: string;
  fortress: number;
  /** Fractions of the layout canvas, from the game pack. Null = laid out automatically. */
  position: [number, number] | null;
}

export interface MapLink {
  source: string;
  target: string;
  has_river: boolean;
  has_crossing: boolean;
  has_mountain: boolean;
}

export interface MapData {
  nodes: MapNode[];
  links: MapLink[];
  clan_colors: Record<string, string>;
  terrain_emoji: Record<string, string>;
}
