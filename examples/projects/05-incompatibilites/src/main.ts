import { Account } from "./account.ts";
import { helper } from "./missing.ts";
import { double } from "./safe.ts";

console.log(double(helper(new Account().balance)));
