import { count } from "./counter.ts";
import { double } from "./safe.ts";

export function doubledCount(): number {
  return double(count);
}
