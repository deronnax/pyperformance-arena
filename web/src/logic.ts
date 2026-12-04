// Pure selection, filtering and formatting. Ratios are computed by the Python
// pipeline; this module never derives a timing that was not measured.
import type { HistorySeries, Pair, Result, RunIndex, Runtime, Status } from "./types.ts";

export interface Filters {
  arch: string;
  env: string;
  run: string;
  baseline: string;
  interpreter: string;
  version: string;
  variant: string;
  benchmark: string;
  status: string;
}

export const emptyFilters: Filters = {
  arch: "",
  env: "",
  run: "",
  baseline: "",
  interpreter: "",
  version: "",
  variant: "",
  benchmark: "",
  status: "",
};

/** "2.00× faster" means the candidate needs half the baseline's time. */
export function ratioLabel(speedup: number | null): string {
  if (speedup === null || !(speedup > 0)) return "—";
  const faster = speedup >= 1;
  const factor = faster ? speedup : 1 / speedup;
  if (factor.toFixed(2) === "1.00") return "same speed";
  return `${factor.toFixed(2)}× ${faster ? "faster" : "slower"}`;
}

export function formatTime(value: number | null, unit: string | null): string {
  if (value === null) return "—";
  if (unit !== "second") return `${value.toPrecision(4)} ${unit ?? ""}`.trim();
  for (const [scale, suffix] of [
    [1, "s"],
    [1e-3, "ms"],
    [1e-6, "µs"],
  ] as const) {
    if (value >= scale) return `${(value / scale).toPrecision(3)} ${suffix}`;
  }
  return `${(value / 1e-9).toPrecision(3)} ns`;
}

export function dispersion(result: Result): string {
  if (result.stdev === null || !result.mean) return "";
  return `±${((100 * result.stdev) / result.mean).toFixed(1)}%`;
}

export const environmentKey = (run: RunIndex): string =>
  `${run.runner_class} · ${run.runner_label} · ${run.os}`;

export const unique = <T>(values: T[]): T[] => [...new Set(values)];

/** Runs for the chosen architecture and environment, newest first. */
export function runsFor(runs: RunIndex[], arch: string, env: string): RunIndex[] {
  return runs
    .filter((r) => r.architecture === arch && (!env || environmentKey(r) === env))
    .sort((a, b) => b.created_at_utc.localeCompare(a.created_at_utc));
}

/** Latest run that supports a comparison, preferring CI over local ones. */
export function defaultRun(runs: RunIndex[]): RunIndex | undefined {
  const score = (r: RunIndex) => (r.has_comparison ? 2 : 0) + (r.source !== "local" ? 1 : 0);
  return [...runs].sort(
    (a, b) => score(b) - score(a) || b.created_at_utc.localeCompare(a.created_at_utc),
  )[0];
}

/** Resolve filters against the available data, dropping values that do not exist. */
export function resolveSelection(runs: RunIndex[], filters: Filters) {
  const architectures = unique(runs.map((r) => r.architecture)).sort().reverse();
  const arch = architectures.includes(filters.arch) ? filters.arch : (architectures[0] ?? "");
  const environments = unique(runsFor(runs, arch, "").map(environmentKey));
  const wanted = environments.includes(filters.env) ? filters.env : "";
  const candidates = runsFor(runs, arch, wanted);
  const run = candidates.find((r) => r.run_id === filters.run) ?? defaultRun(candidates);
  const env = run ? environmentKey(run) : wanted;
  return { architectures, arch, environments, env, runs: runsFor(runs, arch, env), run };
}

export function filterRuntimes(runtimes: Runtime[], f: Filters): Runtime[] {
  return runtimes.filter(
    (r) =>
      (!f.interpreter || r.interpreter === f.interpreter) &&
      (!f.version || (r.implementation_version ?? r.pinned_version) === f.version) &&
      (!f.variant || r.build_variant === f.variant),
  );
}

/** Benchmarks matching the text filter and, if set, having that status on a shown runtime. */
export function filterNames(
  results: Result[],
  runtimeIds: string[],
  keys: { benchmark: string; name: string }[],
  f: Filters,
): { benchmark: string; name: string }[] {
  const text = f.benchmark.trim().toLowerCase();
  return keys.filter((key) => {
    if (text && !`${key.benchmark} ${key.name}`.toLowerCase().includes(text)) return false;
    if (!f.status) return true;
    return runtimeIds.some((id) => statusOf(results, id, key) === (f.status as Status));
  });
}

export function resultFor(
  results: Result[],
  runtimeId: string,
  key: { benchmark: string; name: string },
): Result | undefined {
  const mine = results.filter((r) => r.runtime_id === runtimeId && r.benchmark === key.benchmark);
  return mine.find((r) => r.name === key.name) ?? mine.find((r) => r.status !== "passed");
}

export function statusOf(
  results: Result[],
  runtimeId: string,
  key: { benchmark: string; name: string },
): Status {
  return resultFor(results, runtimeId, key)?.status ?? "not_run";
}

export function findPair(pairs: Pair[], baseline: string, candidate: string): Pair | undefined {
  return pairs.find((p) => p.baseline === baseline && p.candidate === candidate);
}

export function historyFor(series: HistorySeries[], run: RunIndex): HistorySeries[] {
  return series.filter(
    (s) =>
      s.architecture === run.architecture &&
      s.runner_class === run.runner_class &&
      s.runner_label === run.runner_label &&
      s.machine_id === run.machine_id &&
      s.mode === run.mode &&
      s.selection_id === run.selection_id &&
      s.measurement_id === run.measurement_id,
  );
}

/** Position of a ratio on a symmetric log axis: -1 … 0 (parity) … +1. */
/** Qualifier for a per-benchmark ratio: unstable dispersion or a non-significant difference. */
export function rowNote(row: { unstable: boolean; significant: boolean | null }): string {
  const notes = [];
  if (row.significant === false) notes.push("not significant");
  if (row.unstable) notes.push("unstable");
  return notes.join(", ");
}

export function logPosition(speedup: number, extent: number): number {
  return Math.log2(speedup) / Math.log2(extent);
}

export function axisExtent(ratios: number[]): number {
  const widest = Math.max(2, ...ratios.map((r) => Math.max(r, 1 / r)));
  return 2 ** Math.ceil(Math.log2(widest));
}
