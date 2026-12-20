import { addUser, findUser, rename } from "./user-service.ts";

export function testAddRefusesDuplicates(): void {
  const names: string[] = ["Alice"];
  if (addUser(names, "Alice") || names.length !== 1) {
    throw new Error("doublon accepté");
  }
}

export function testFindUser(): void {
  if (findUser(["a", "b"], "b") !== 1) {
    throw new Error("mauvais index");
  }
}

export function testRenameNeedsAdmin(): void {
  const names: string[] = ["Alice", "Bob"];
  if (rename(names, ["admin", "lecteur"], "Bob", "Alice", "Eve")) {
    throw new Error("droits ignorés");
  }
}
