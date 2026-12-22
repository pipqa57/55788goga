export interface HouseSpec {
  /** Angle around the square in radians; 0 faces the opening camera. */
  angle: number;
  r: number;
  w: number;
  d: number;
  h: number;
  wall: string;
  roof: string;
  church?: boolean;
}

const house = (
  deg: number, r: number, w: number, d: number, h: number,
  wall: string, roof: string, church = false,
): HouseSpec => ({ angle: (deg * Math.PI) / 180, r, w, d, h, wall, roof, church });

export const HOUSES: HouseSpec[] = [
  house(60, 15.5, 4.4, 5, 2.7, "#b9534a", "#4a3038"),
  house(92, 15, 4.8, 4.6, 3.1, "#e3cda6", "#5a3a36"),
  house(124, 16, 4.4, 5.2, 3.6, "#6f93a0", "#3b3448"),
  house(152, 19, 5, 5, 3, "#d9a35c", "#4a3038"),
  house(179, 23, 5, 5, 3.6, "#b9534a", "#3b3448"),
  house(205, 20, 4.8, 7, 4, "#e6dccb", "#3b3f58", true),
  house(236, 15.5, 4.6, 5, 3.2, "#d9a35c", "#5a3a36"),
  house(266, 15, 4.8, 4.8, 2.8, "#6f93a0", "#4a3038"),
  house(299, 16, 4.4, 5, 3.4, "#e3cda6", "#4a3038"),
  house(108, 26, 4.6, 5, 3, "#d9a35c", "#3b3448"),
  house(252, 26, 4.6, 5, 3.2, "#b9534a", "#5a3a36"),
];
