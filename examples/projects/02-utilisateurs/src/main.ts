import { describe } from "./format/index.ts";
import * as roles from "./roles.ts";
import { addUser, rename as renameUser } from "./user-service.ts";

const names: string[] = ["Alice", "Bob"];
const grants: string[] = ["admin", "lecteur"];

function printAll(): void {
  for (const name of names) {
    console.log(describe(name, roles.roleOf(names, grants, name)));
  }
}

if (addUser(names, "Chloé")) {
  grants.push("lecteur");
}
if (!addUser(names, "Bob")) {
  console.log("doublon refusé");
}
if (!renameUser(names, grants, "Bob", "Alice", "Eve")) {
  console.log("modification refusée");
}
renameUser(names, grants, "Alice", "Bob", "Bruno");
printAll();
