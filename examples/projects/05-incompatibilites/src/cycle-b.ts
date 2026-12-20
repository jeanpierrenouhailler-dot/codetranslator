import { start } from "./cycle-a.ts";

export const STEP: number = 1;

export function next(): number {
  return start() + STEP;
}
