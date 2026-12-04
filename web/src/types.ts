export type Status =
  | "passed"
  | "failed"
  | "unsupported"
  | "dependency_error"
  | "timeout"
  | "skipped"
  | "not_run";

export interface RunIndex {
  run_id: string;
  created_at_utc: string;
  architecture: string;
  source: string;
  runner_class: string;
  runner_label: string;
  machine_id: string;
  mode: string;
  reliability: string;
  complete: boolean;
  actions_run_url: string | null;
  os: string;
  cpu_model: string | null;
  suite_version: string;
  selection_id: string;
  measurement_id: string;
  has_comparison: boolean;
  results_path: string;
  comparisons_path: string;
}

export interface HistoryPoint {
  run_id: string;
  created_at_utc: string;
  speedup: number | null;
  common: number;
  selected: number;
  version: string | null;
  baseline_version: string | null;
  cpu_model: string | null;
}

export interface HistorySeries {
  architecture: string;
  runner_class: string;
  runner_label: string;
  machine_id: string;
  mode: string;
  selection_id: string;
  measurement_id: string;
  runtime_id: string;
  baseline_id: string;
  points: HistoryPoint[];
}

export interface Manifest {
  schema_version: number;
  generated_at_utc: string;
  baseline_id: string;
  thresholds: { min_common_benchmarks: number; min_common_fraction: number };
  runs: RunIndex[];
  history: HistorySeries[];
}

export interface Runtime {
  id: string;
  interpreter: string;
  build_variant: string;
  build_label?: string;
  build_flags: string[];
  build_description?: string;
  warmup_note?: string | null;
  pinned_version: string;
  interpreter_revision: string;
  distribution: string;
  source_url?: string | null;
  source_sha256?: string | null;
  status: "ready" | "unsupported" | "install_failed" | "skipped";
  error: string | null;
  implementation_version?: string;
  python_language_version?: string;
  version_string?: string;
  compiler?: string;
  config_args?: string | null;
  cflags?: string | null;
  ldflags?: string | null;
  benchmark_packages?: string[];
  install_log_path?: string | null;
}

export interface Result {
  runtime_id: string;
  benchmark: string;
  name: string;
  status: Status;
  unit: string | null;
  median: number | null;
  mean: number | null;
  stdev: number | null;
  mad: number | null;
  value_count: number;
  inner_loops: number | null;
  runs: { loops: number; warmups: number[]; values: number[] }[];
  error: string | null;
  duration_seconds: number | null;
  log_path: string | null;
  raw_result_path: string | null;
}

export interface ResultSet {
  run_id: string;
  created_at_utc: string;
  complete: boolean;
  reliability: string;
  source: string;
  runner_class: string;
  runner_label: string;
  machine_id: string;
  actions_run_url: string | null;
  project_revision?: string | null;
  architecture: string;
  mode: string;
  machine: Record<string, unknown> & { toolchains: Record<string, string | null> };
  suite: {
    name: string;
    version: string;
    revision: string;
    pyperf_version: string;
    selection_id: string;
    benchmarks: string[];
    pyperf_args: string[];
    timeout_seconds: number;
  };
  measurement?: {
    cpu_affinity: string | null;
    loops: Record<string, { sha256: string; benchmarks: string[] }>;
  };
  runtimes: Runtime[];
  results: Result[];
}

export interface Row {
  benchmark: string;
  name: string;
  baseline_status: Status;
  candidate_status: Status;
  speedup: number | null;
  excluded_reason: string | null;
  unstable: boolean;
  significant: boolean | null;
}

export interface Pair {
  baseline: string;
  candidate: string;
  common: number;
  selected: number;
  aggregate_speedup: number | null;
  insufficient_reason: string | null;
  min_speedup: number | null;
  max_speedup: number | null;
  unstable_count: number;
  not_significant_count: number;
  rows: Row[];
}

export interface Comparisons {
  run_id: string;
  coverage: Record<string, { passed: number; selected: number; by_status: Record<string, number> }>;
  pairs: Pair[];
}
