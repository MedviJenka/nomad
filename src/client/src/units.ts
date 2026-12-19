export const M_TO_FT = 3.28084;

export const toFeet = (m: number): number => m * M_TO_FT;

/** Altitude always shown in metres and feet, e.g. "26.5 m / 87 ft". */
export function formatAltitude(m: number): string {
  return `${m.toFixed(1)} m / ${toFeet(m).toFixed(0)} ft`;
}
