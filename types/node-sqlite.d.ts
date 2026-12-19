declare module 'node:sqlite' {
  export interface StatementResultingChanges {
    changes: number | bigint;
    lastInsertRowid: number | bigint;
  }

  export interface StatementSync {
    run(...anonymousParameters: Array<string | number | bigint | Uint8Array | null>): StatementResultingChanges;
    get(...anonymousParameters: Array<string | number | bigint | Uint8Array | null>): Record<string, unknown> | undefined;
    all(...anonymousParameters: Array<string | number | bigint | Uint8Array | null>): Array<Record<string, unknown>>;
  }

  export class DatabaseSync {
    constructor(location: string);
    exec(source: string): void;
    prepare(source: string): StatementSync;
    close(): void;
  }
}
