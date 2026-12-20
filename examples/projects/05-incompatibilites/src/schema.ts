import { z } from "zod";

export function isNumber(value: number): boolean {
  return z.number().safeParse(value).success;
}
