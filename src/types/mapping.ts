/** Contract translation-mapping 1.0.0 (shared/schemas/translation-mapping.v1.0.0.schema.json). */

export type MappingState = 'exact' | 'partial' | 'multiple' | 'unavailable';

export type MappedNodeType =
  | 'function'
  | 'method'
  | 'class'
  | 'statement'
  | 'variable'
  | 'constant'
  | 'import'
  | 'condition'
  | 'loop'
  | 'return'
  | 'exception'
  | 'expression'
  | 'parameter';

export interface SourcePoint {
  line: number;
  column: number;
}

/** Lines counted from 1, end_line included; columns from 1, end_column excluded. */
export interface TargetRange {
  start_line: number;
  end_line: number;
  start_column?: number;
  end_column?: number;
}

export interface MappingEntry {
  ir_id: string;
  node_type: MappedNodeType;
  kind: string | null;
  name: string | null;
  source: { start: SourcePoint; end: SourcePoint } | null;
  parent: string | null;
  state: MappingState;
  targets: TargetRange[];
}

export interface TranslationMapping {
  contract: 'translation-mapping';
  version: string;
  ir_version: string;
  status: 'available' | 'unavailable' | 'not_translated';
  reason: string | null;
  method: string;
  source_language: string;
  target_language: string;
  translation_status: string;
  translated_code: string | null;
  entries: MappingEntry[];
  summary: Record<MappingState, number>;
}
