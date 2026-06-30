// 客户数据接入类型（PRD prd-data-ingestion-field-mapping，前端 US-012~017）。

export interface ClassifyCandidate {
  spoke: string;
  name: string;
  coverage: number;
  required_hit: number;
  required_total: number;
  has_patient_key: boolean;
}

export interface ClassifyMeta {
  spoke: string | null;
  ambiguous: boolean;
  matched: Record<string, string>;
  candidates: ClassifyCandidate[];
  reason: string;
  manual?: boolean;
}

export interface DatasetFileView {
  id: string;
  filename: string;
  spoke: string | null;
  n_rows: number;
  columns: string[];
  classify_meta: ClassifyMeta;
}

export interface DatasetListItem {
  id: string;
  name: string;
  status: string;
  patient_count: number;
  file_count: number;
  created_at: string;
  ingested_at: string | null;
}

export interface PreflightReport {
  overall: string; // green/yellow/red
  overall_emoji?: string;
  fatal_errors?: string[];
  keys: {
    primary: string;
    coverage: number;
    total: number;
    hit: number;
    verdict: string;
    emoji: string;
    label: string;
    per_spoke: Record<string, number>;
    misses: string[];
  } | null;
  time_windows?: Array<{
    spoke: string;
    name: string;
    out_rate: number;
    verdict: string;
    emoji: string;
    note: string;
  }>;
  spoke_warnings?: Record<string, string[]>;
}

export interface DatasetView {
  id: string;
  name: string;
  status: string;
  hospital_code: string | null;
  row_counts: Record<string, number>;
  preflight: PreflightReport | null;
  node_positions: Record<string, { x: number; y: number }>;
  created_at: string;
  ingested_at: string | null;
  files: DatasetFileView[];
}

export interface FieldMapEntry {
  col: string;
  auto?: boolean;
}

export interface MappingView {
  spoke: string;
  key_mode: string; // synth/asis/bridge
  bridge_config: { file?: string; source_col?: string; canonical_col?: string } | null;
  field_map: Record<string, FieldMapEntry>;
  date_decisions: Record<string, boolean>;
}

export interface SpokeFieldMeta {
  key: string;
  name: string;
  required: boolean;
  is_date: boolean;
}

export interface SpokeMeta {
  key: string;
  name: string;
  id_form: string | null;
  has_bridge: boolean;
  fields: SpokeFieldMeta[];
}

export interface DateAmbiguity {
  spoke: string;
  decision_key: string;
  source_col: string;
  field: string;
  dominant_shape: string;
  current: boolean | null;
}

export interface IngestSummary {
  dataset_id: string;
  status: string;
  patient_count: number;
  row_counts: Record<string, number>;
  materialize: {
    written?: Record<string, number>;
    reload?: Record<string, string>;
    note?: string;
  };
}
