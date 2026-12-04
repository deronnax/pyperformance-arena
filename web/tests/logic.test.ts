import { describe, expect, it } from "vitest";
import {
  axisExtent,
  defaultRun,
  emptyFilters,
  filterNames,
  filterRuntimes,
  formatTime,
  historyFor,
  logPosition,
  ratioLabel,
  rowNote,
  resolveSelection,
  statusOf,
} from "../src/logic.ts";
import type { HistorySeries, Result, RunIndex, Runtime } from "../src/types.ts";

// Synthetic objects for tests only.
const run = (run_id: string, over: Partial<RunIndex> = {}): RunIndex =>
  ({
    run_id,
    created_at_utc: "2000-01-01T00:00:00Z",
    architecture: "x86_64",
    source: "github-hosted-actions",
    runner_class: "c",
    runner_label: "l",
    machine_id: "m",
    os: "o",
    mode: "smoke",
    selection_id: "s",
    measurement_id: "m",
    has_comparison: true,
    ...over,
  }) as RunIndex;

const result = (runtime_id: string, benchmark: string, status: Result["status"]): Result =>
  ({ runtime_id, benchmark, name: benchmark, status }) as Result;

describe("ratios", () => {
  it("2 s baseline vs 1 s candidate reads as 2× faster", () => {
    expect(ratioLabel(2 / 1)).toBe("2.00× faster");
    expect(ratioLabel(1 / 2)).toBe("2.00× slower");
    expect(ratioLabel(1.001)).toBe("same speed");
  });
  it("never turns a missing value into a number", () => {
    expect(ratioLabel(null)).toBe("—");
    expect(ratioLabel(0)).toBe("—");
    expect(formatTime(null, null)).toBe("—");
  });
  it("formats units", () => {
    expect(formatTime(0.0064, "second")).toBe("6.40 ms");
    expect(formatTime(2.5e-7, "second")).toBe("250 ns");
  });
  it("labels significance and stability", () => {
    expect(rowNote({ unstable: false, significant: true })).toBe("");
    expect(rowNote({ unstable: false, significant: null })).toBe("");
    expect(rowNote({ unstable: true, significant: false })).toBe("not significant, unstable");
  });
  it("is symmetric on the log axis", () => {
    expect(logPosition(1, 4)).toBe(0);
    expect(logPosition(2, 4)).toBe(-logPosition(0.5, 4));
    expect(axisExtent([0.2, 1.5])).toBe(8);
    expect(axisExtent([])).toBe(2);
  });
});

describe("selection and filtering", () => {
  it("prefers the latest comparable CI run", () => {
    const runs = [
      run("old"),
      run("broken", { created_at_utc: "2001-01-01T00:00:00Z", has_comparison: false }),
      run("local", { created_at_utc: "2002-01-01T00:00:00Z", source: "local" }),
      run("good", { created_at_utc: "2000-06-01T00:00:00Z" }),
    ];
    expect(defaultRun(runs)?.run_id).toBe("good");
  });
  it("keeps architectures apart", () => {
    const runs = [run("x"), run("a", { architecture: "aarch64" })];
    const chosen = resolveSelection(runs, { ...emptyFilters, arch: "aarch64", run: "x" });
    expect(chosen.run?.run_id).toBe("a");
    expect(chosen.runs.map((r) => r.run_id)).toEqual(["a"]);
  });
  it("handles an empty history", () => {
    expect(resolveSelection([], emptyFilters).run).toBeUndefined();
  });
  it("filters runtimes by interpreter, version and variant", () => {
    const runtimes = [
      { interpreter: "cpython", build_variant: "pgo", implementation_version: "1" },
      { interpreter: "pypy", build_variant: "jit", pinned_version: "2" },
    ] as Runtime[];
    expect(filterRuntimes(runtimes, { ...emptyFilters, variant: "pgo" })).toHaveLength(1);
    expect(filterRuntimes(runtimes, { ...emptyFilters, version: "2" })[0].interpreter).toBe("pypy");
    expect(filterRuntimes(runtimes, emptyFilters)).toHaveLength(2);
  });
  it("filters benchmarks by name and status; absent results are not_run", () => {
    const results = [result("p", "alpha", "passed"), result("p", "beta", "timeout")];
    const keys = ["alpha", "beta", "gamma"].map((n) => ({ benchmark: n, name: n }));
    const names = (f: Partial<typeof emptyFilters>) =>
      filterNames(results, ["p"], keys, { ...emptyFilters, ...f }).map((k) => k.name);
    expect(names({ status: "timeout" })).toEqual(["beta"]);
    expect(names({ status: "not_run" })).toEqual(["gamma"]);
    expect(names({ benchmark: "ALP" })).toEqual(["alpha"]);
    expect(statusOf(results, "p", keys[2])).toBe("not_run");
  });
  it("only joins history with the same cohort and selection", () => {
    const series = (over: Partial<HistorySeries>) => ({ ...run("x"), ...over }) as unknown as HistorySeries;
    const all = [series({}), series({ architecture: "aarch64" }), series({ selection_id: "t" }), series({ machine_id: "hx99g" }), series({ measurement_id: "fixed" })];
    expect(historyFor(all, run("x"))).toEqual([all[0]]);
  });
});
