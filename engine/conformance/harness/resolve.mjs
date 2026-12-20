// Lets Node.js load projects written for a bundler: './x' and './x.js' may mean './x.ts'.
import { registerHooks } from 'node:module';

registerHooks({
  resolve(specifier, context, next) {
    try {
      return next(specifier, context);
    } catch (failure) {
      if (!specifier.startsWith('.')) throw failure;
      for (const candidate of [specifier.replace(/\.js$/, '.ts'), `${specifier}.ts`, `${specifier}/index.ts`]) {
        try {
          return next(candidate, context);
        } catch {
          // Try the next form.
        }
      }
      throw failure;
    }
  },
});
