import { findUser } from "./user-service.ts";

export const ADMIN: string = "admin";

export function roleOf(names: string[], roles: string[], name: string): string {
  const index = findUser(names, name);
  if (index < 0) {
    return "inconnu";
  }
  return roles[index];
}

export function canEdit(names: string[], roles: string[], name: string): boolean {
  return roleOf(names, roles, name) === ADMIN;
}
