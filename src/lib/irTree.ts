/**
 * A read-only view of the real IR (`ir_module` of the engine). Nodes are read from the document, never
 * invented: a node is an object carrying an `id`, its type comes from where it sits in the IR (or from
 * its own `node_type`). Children are built only when a node is opened.
 */

export type IrRaw = Record<string, unknown>;
export type IrLevel = 'simple' | 'structured' | 'expert';

export type IrNodeType =
  | 'module'
  | 'import'
  | 'dependency'
  | 'type'
  | 'constant'
  | 'variable'
  | 'function'
  | 'class'
  | 'method'
  | 'parameter'
  | 'statement'
  | 'return'
  | 'condition'
  | 'loop'
  | 'exception'
  | 'expression'
  | 'element';

export interface IrLocation {
  start: { line: number; column: number };
  end: { line: number; column: number };
  file_path?: string;
}

export interface IrNode {
  /** Path in the document: unique even when an id is absent or repeated. */
  key: string;
  id: string | null;
  type: IrNodeType;
  /** Name of the field holding the node in its parent ("body", "operands"…). */
  role: string | null;
  raw: IrRaw;
  location: IrLocation | null;
  depth: number;
}

export const KNOWN_IR_VERSION = '0.3.0';

const ROLE_TYPE: Record<string, IrNodeType> = {
  imports: 'import',
  dependencies: 'dependency',
  types: 'type',
  type_ref: 'type',
  return_type: 'type',
  value_type: 'type',
  error_type: 'type',
  base_types: 'type',
  type_args: 'type',
  constants: 'constant',
  variables: 'variable',
  fields: 'variable',
  variable_decl: 'variable',
  functions: 'function',
  classes: 'class',
  methods: 'method',
  parameters: 'parameter',
  statements: 'statement',
  entry_statements: 'statement',
  body: 'statement',
  consequent: 'statement',
  alternate: 'statement',
  try_body: 'statement',
  catch_body: 'statement',
  finally_body: 'statement',
  init_stmt: 'statement',
  update_stmt: 'statement',
  return_stmt: 'return',
  condition_stmt: 'condition',
  loop_stmt: 'loop',
  exception_stmt: 'exception',
  expression: 'expression',
  target: 'expression',
  value: 'expression',
  initializer: 'expression',
  test: 'expression',
  condition: 'expression',
  iterable: 'expression',
  message_expr: 'expression',
  operands: 'expression',
  default_value: 'expression',
};

export const ROLE_LABEL: Record<string, string> = {
  imports: 'imports',
  dependencies: 'dépendances',
  types: 'types',
  type_ref: 'type',
  return_type: 'type de retour',
  value_type: 'type de la valeur',
  error_type: 'type d’erreur',
  base_types: 'types de base',
  type_args: 'arguments de type',
  constants: 'constantes',
  variables: 'variables',
  fields: 'champs',
  variable_decl: 'déclaration',
  functions: 'fonctions',
  classes: 'classes',
  methods: 'méthodes',
  parameters: 'paramètres',
  statements: 'instructions',
  entry_statements: 'instructions du programme principal',
  body: 'corps',
  consequent: 'si vrai',
  alternate: 'sinon',
  try_body: 'essai',
  catch_body: 'en cas d’erreur',
  finally_body: 'pour finir',
  init_stmt: 'initialisation',
  update_stmt: 'mise à jour',
  return_stmt: 'retour',
  condition_stmt: 'condition',
  loop_stmt: 'boucle',
  exception_stmt: 'exception',
  expression: 'expression',
  target: 'cible',
  value: 'valeur',
  initializer: 'valeur initiale',
  test: 'test',
  condition: 'condition',
  iterable: 'parcourt',
  message_expr: 'message',
  operands: 'opérandes',
  default_value: 'valeur par défaut',
};

export const TYPE_LABEL: Record<IrNodeType, string> = {
  module: 'Module',
  import: 'Import',
  dependency: 'Dépendance',
  type: 'Type',
  constant: 'Constante',
  variable: 'Variable',
  function: 'Fonction',
  class: 'Classe',
  method: 'Méthode',
  parameter: 'Paramètre',
  statement: 'Instruction',
  return: 'Retour',
  condition: 'Condition',
  loop: 'Boucle',
  exception: 'Exception',
  expression: 'Expression',
  element: 'Élément',
};

function isObject(value: unknown): value is IrRaw {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isNode(value: unknown): value is IrRaw {
  return isObject(value) && typeof value.id === 'string';
}

function str(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

function locationOf(raw: IrRaw): IrLocation | null {
  const loc = raw.location;
  if (!isObject(loc) || !isObject(loc.start) || !isObject(loc.end)) return null;
  const start = loc.start as { line?: unknown; column?: unknown };
  const end = loc.end as { line?: unknown; column?: unknown };
  if (typeof start.line !== 'number' || typeof end.line !== 'number') return null;
  return {
    start: { line: start.line, column: Number(start.column ?? 1) },
    end: { line: end.line, column: Number(end.column ?? 1) },
    file_path: str(loc.file_path) ?? undefined,
  };
}

function typeOf(raw: IrRaw, role: string | null): IrNodeType {
  const own = str(raw.node_type);
  if (own && own in TYPE_LABEL) return own as IrNodeType;
  if (role && ROLE_TYPE[role]) return ROLE_TYPE[role];
  if ('operands' in raw && 'kind' in raw) return 'expression';
  return 'element';
}

export type IrInspection =
  | { state: 'ok'; version: string; known: boolean }
  | { state: 'empty'; version: string; known: boolean }
  | { state: 'unknown'; reason: string };

const CONTENT_KEYS = ['imports', 'dependencies', 'types', 'constants', 'variables', 'functions', 'classes', 'statements', 'entry_statements'];

export function inspectIr(ir: unknown): IrInspection {
  if (!isObject(ir)) return { state: 'unknown', reason: 'Le document reçu n’est pas un objet IR.' };
  const version = str(ir.schema_version);
  if (!version || typeof ir.id !== 'string') {
    return { state: 'unknown', reason: 'Le document n’a ni version de schéma ni identifiant : ce n’est pas une IR reconnue.' };
  }
  const known = version === KNOWN_IR_VERSION;
  const empty = CONTENT_KEYS.every((k) => !Array.isArray(ir[k]) || (ir[k] as unknown[]).length === 0);
  return { state: empty ? 'empty' : 'ok', version, known };
}

export function rootNode(ir: IrRaw): IrNode {
  return { key: 'module', id: str(ir.id), type: 'module', role: null, raw: ir, location: locationOf(ir), depth: 0 };
}

/** Children of a node, in document order, grouped by the field that holds them. */
export function childrenOf(node: IrNode): IrNode[] {
  const out: IrNode[] = [];
  for (const [role, value] of Object.entries(node.raw)) {
    if (role === 'location' || role === 'provenance' || role === 'diagnostics') continue;
    const items = Array.isArray(value) ? value : [value];
    items.forEach((item, index) => {
      if (!isNode(item)) return;
      out.push({
        key: `${node.key}.${role}${Array.isArray(value) ? `[${index}]` : ''}`,
        id: item.id as string,
        type: typeOf(item, role),
        role,
        raw: item,
        location: locationOf(item),
        depth: node.depth + 1,
      });
    });
  }
  return out;
}

const HIDDEN_IN_SIMPLE: ReadonlySet<IrNodeType> = new Set(['type', 'expression', 'parameter', 'dependency']);
const HIDDEN_IN_STRUCTURED: ReadonlySet<IrNodeType> = new Set(['type']);

export function visibleChildren(node: IrNode, level: IrLevel): IrNode[] {
  const all = childrenOf(node);
  if (level === 'expert') return all;
  const hidden = level === 'simple' ? HIDDEN_IN_SIMPLE : HIDDEN_IN_STRUCTURED;
  const shown = all.filter((child) => !hidden.has(child.type));
  if (level === 'structured') return shown;
  // Simple view: a statement shows the statements it holds (a loop its body), not the wrapper around them;
  // expressions and parameters are summed up in the sentence of their parent.
  return shown.flatMap((child) =>
    node.type === 'statement' && ['return', 'condition', 'loop', 'exception'].includes(child.type) ? visibleChildren(child, level) : [child]
  );
}

export function hasChildren(node: IrNode, level: IrLevel): boolean {
  return visibleChildren(node, level).length > 0;
}

function names(list: unknown): string[] {
  return Array.isArray(list) ? list.filter(isObject).map((p) => str(p.name) ?? '?') : [];
}

function typeName(raw: unknown): string | null {
  return isObject(raw) ? str(raw.name) : null;
}

function exprText(raw: unknown): string | null {
  if (!isObject(raw)) return null;
  const kind = str(raw.kind);
  if (kind === 'identifier' || kind === 'literal') return str(raw.raw);
  if (kind === 'call') return str(raw.callee) ? `${raw.callee}(…)` : null;
  if (kind === 'binary' && Array.isArray(raw.operands) && raw.operands.length === 2) {
    const [a, b] = raw.operands.map(exprText);
    if (a && b && str(raw.operator)) return `${a} ${raw.operator} ${b}`;
  }
  return null;
}

const EXPR_SIMPLE: Record<string, string> = {
  literal: 'Valeur fixe',
  identifier: 'Nom',
  call: 'Appel',
  binary: 'Opération',
  unary: 'Opération sur une valeur',
  member: 'Accès à un membre',
  array: 'Liste de valeurs',
  index: 'Accès par position',
  raw: 'Texte conservé',
};

const STATEMENT_SIMPLE: Record<string, string> = {
  expression: 'Exécute une expression',
  assignment: 'Range une valeur',
  return: 'Renvoie un résultat',
  condition: 'Fait un choix',
  loop: 'Répète des instructions',
  exception: 'Gère une erreur',
  declaration: 'Déclare un nom',
  break: 'Sort de la boucle',
  continue: 'Passe au tour suivant',
  comment: 'Commentaire',
  raw: 'Texte conservé tel quel',
};

/** One line describing the node, in the words of the chosen level. Only fields present in the IR are used. */
export function describe(node: IrNode, level: IrLevel): string {
  const r = node.raw;
  const name = str(r.name);
  switch (node.type) {
    case 'module':
      return level === 'simple' ? `Le programme « ${name ?? '?'} »` : `Module ${name ?? ''} · IR ${str(r.schema_version) ?? '?'}`;
    case 'function':
    case 'method': {
      const params = names(r.parameters);
      const ret = typeName(r.return_type);
      if (level === 'simple') {
        const what = node.type === 'method' ? 'Méthode' : 'Fonction';
        const takes = params.length ? `reçoit ${params.length === 1 ? 'une valeur' : `${params.length} valeurs`} (${params.join(', ')})` : 'ne reçoit rien';
        return `${what} « ${name} » : ${takes}${ret ? `, donne un résultat de type ${ret}` : ''}`;
      }
      return `${TYPE_LABEL[node.type]} ${name}(${params.join(', ')})${ret ? ` → ${ret}` : ''}`;
    }
    case 'class': {
      const methods = Array.isArray(r.methods) ? r.methods.length : 0;
      const fields = Array.isArray(r.fields) ? r.fields.length : 0;
      return level === 'simple'
        ? `Classe « ${name} » : ${methods} méthode${methods > 1 ? 's' : ''}, ${fields} champ${fields > 1 ? 's' : ''}`
        : `Classe ${name}`;
    }
    case 'parameter':
      return `${level === 'simple' ? 'Valeur reçue' : 'Paramètre'} ${name}${typeName(r.type_ref) ? ` : ${typeName(r.type_ref)}` : ''}`;
    case 'variable':
      return `${level === 'simple' ? 'Variable' : `Variable (${str(r.scope) ?? '?'})`} « ${name} »${typeName(r.type_ref) ? ` : ${typeName(r.type_ref)}` : ''}`;
    case 'constant':
      return `Constante « ${name} »${typeName(r.type_ref) ? ` : ${typeName(r.type_ref)}` : ''}`;
    case 'import':
      return level === 'simple' ? `Utilise « ${str(r.source) ?? '?'} »` : `Import ${str(r.source) ?? '?'}`;
    case 'dependency':
      return `Dépendance ${name ?? '?'}`;
    case 'type':
      return `Type ${name ?? '?'}${str(r.kind) ? ` (${r.kind})` : ''}`;
    case 'statement': {
      const kind = str(r.kind) ?? '?';
      if (level !== 'simple') return `Instruction · ${kind}`;
      const base = STATEMENT_SIMPLE[kind] ?? `Instruction ${kind}`;
      if (kind === 'assignment') {
        const target = exprText(r.target);
        return target ? `${base} dans « ${target} »` : base;
      }
      if (kind === 'loop' && isObject(r.loop_stmt) && str(r.loop_stmt.binding_name)) return `${base} (pour chaque ${r.loop_stmt.binding_name})`;
      if (kind === 'declaration' && isObject(r.variable_decl) && str(r.variable_decl.name)) return `${base} : « ${r.variable_decl.name} »`;
      if (kind === 'expression' && isObject(r.expression) && str(r.expression.callee)) return `Appelle « ${r.expression.callee} »`;
      return base;
    }
    case 'return':
      return level === 'simple' ? 'Renvoie un résultat' : 'Retour';
    case 'condition':
      return level === 'simple' ? 'Choix : si … sinon' : 'Condition';
    case 'loop':
      return level === 'simple' ? 'Répétition' : `Boucle · ${str(r.loop_kind) ?? '?'}`;
    case 'exception':
      return level === 'simple' ? 'Gestion d’erreur' : `Exception · ${str(r.action) ?? '?'}`;
    case 'expression': {
      const kind = str(r.kind) ?? '?';
      const text = exprText(r);
      if (level === 'simple') return `${EXPR_SIMPLE[kind] ?? 'Expression'}${text ? ` : ${text}` : ''}`;
      return `Expression · ${kind}${str(r.operator) ? ` « ${r.operator} »` : ''}${text ? ` — ${text}` : ''}`;
    }
    default:
      return name ?? TYPE_LABEL[node.type];
  }
}

/** Scalar properties of a node, as stored in the IR (no derived value). */
export function properties(node: IrNode): Array<[string, string]> {
  const out: Array<[string, string]> = [];
  for (const [key, value] of Object.entries(node.raw)) {
    if (key === 'location' || key === 'provenance') continue;
    if (value === null || value === undefined) continue;
    if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
      out.push([key, String(value)]);
    } else if (Array.isArray(value) && value.every((v) => typeof v === 'string')) {
      if (value.length) out.push([key, value.join(', ')]);
    }
  }
  return out;
}

export interface IrStats {
  total: number;
  byType: Partial<Record<IrNodeType, number>>;
}

/** Counts every node of the document once (no tree is kept). */
export function irStats(ir: IrRaw): IrStats {
  const byType: Partial<Record<IrNodeType, number>> = {};
  let total = 0;
  const stack: IrNode[] = [rootNode(ir)];
  while (stack.length) {
    const node = stack.pop()!;
    total += 1;
    byType[node.type] = (byType[node.type] ?? 0) + 1;
    stack.push(...childrenOf(node));
  }
  return { total, byType };
}

/** Path of keys from the root to the node with this id, to open the tree on it. */
export function pathTo(ir: IrRaw, id: string): string[] | null {
  const walk = (node: IrNode, trail: string[]): string[] | null => {
    if (node.id === id) return [...trail, node.key];
    for (const child of childrenOf(node)) {
      const found = walk(child, [...trail, node.key]);
      if (found) return found;
    }
    return null;
  };
  return walk(rootNode(ir), []);
}

export function findByKey(ir: IrRaw, key: string): IrNode | null {
  const stack: IrNode[] = [rootNode(ir)];
  while (stack.length) {
    const node = stack.pop()!;
    if (node.key === key) return node;
    if (key.startsWith(node.key)) stack.push(...childrenOf(node));
  }
  return null;
}

export function provenanceOf(ir: IrRaw): Array<[string, string]> {
  const p = ir.provenance;
  if (!isObject(p)) return [];
  return Object.entries(p)
    .filter(([, v]) => v !== null && v !== '' && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => [k, Array.isArray(v) ? v.join(', ') : String(v)]);
}
