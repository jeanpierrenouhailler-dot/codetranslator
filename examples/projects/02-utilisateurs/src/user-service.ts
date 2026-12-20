import { canEdit } from "./roles.ts";

/**
 * Cherche la position d'un utilisateur.
 * Retourne -1 s'il est absent.
 */
export function findUser(names: string[], wanted: string): number {
  for (let i = 0; i < names.length; i++) {
    if (names[i] === wanted) {
      return i;
    }
  }
  return -1;
}

export function addUser(names: string[], name: string): boolean {
  if (name.length === 0 || findUser(names, name) >= 0) {
    return false;
  }
  names.push(name);
  return true;
}

export function rename(names: string[], roles: string[], actor: string, from_name: string, to_name: string): boolean {
  if (!canEdit(names, roles, actor)) {
    return false;
  }
  const index = findUser(names, from_name);
  if (index < 0) {
    throw new Error("utilisateur introuvable");
  }
  names[index] = to_name;
  return true;
}
