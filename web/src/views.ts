import { h, link, table } from "./dom.ts";
import {
  axisExtent,
  dispersion,
  filterNames,
  filterRuntimes,
  findPair,
  formatTime,
  historyFor,
  logPosition,
  ratioLabel,
  resultFor,
  rowNote,
  type Filters,
} from "./logic.ts";
import type {
  Comparisons,
  Manifest,
  Pair,
  Result,
  ResultSet,
  RunIndex,
  Runtime,
} from "./types.ts";

export interface Context {
  manifest: Manifest;
  run: RunIndex;
  data: ResultSet;
  comparisons: Comparisons;
  filters: Filters;
  baseline: string;
  candidate: string;
  sort: string;
  setCandidate(id: string): void;
  setSort(id: string): void;
}

const dataUrl = (path: string) => `data/${path}`;
const runtimeName = (r: Runtime) =>
  `${r.interpreter} ${r.implementation_version ?? r.pinned_version} (${r.build_label ?? r.build_variant})`;
const badge = (status: string) => h("span", { class: `badge ${status}` }, status);

export function banner(c: Context): HTMLElement {
  const { data } = c;
  const shared = data.runner_class === "github-hosted-shared";
  return h(
    "p",
    { class: "banner", role: "note" },
    h("strong", {}, `${data.reliability} · ${shared ? "shared hosted runner" : data.runner_class}`),
    shared
      ? " — noisy virtual machines; not an authoritative ranking."
      : " — not measured on the project's CI; do not treat as reference figures.",
    data.complete ? "" : " This run is INCOMPLETE.",
    " ",
    data.actions_run_url ? link(data.actions_run_url, "Actions run") : "",
  );
}

export function overview(c: Context): HTMLElement {
  const { data, comparisons, baseline } = c;
  const base = data.runtimes.find((r) => r.id === baseline)!;
  const shown = filterRuntimes(data.runtimes, c.filters).filter((r) => r.status !== "skipped");
  const skipped = data.runtimes.filter((r) => r.status === "skipped");
  const rows = shown.map((r) => {
    const cover = comparisons.coverage[r.id];
    const pair = findPair(comparisons.pairs, baseline, r.id);
    const differs =
      r.python_language_version &&
      minor(r.python_language_version) !== minor(base.python_language_version ?? "");
    let speed: (Node | string)[];
    if (r.id === baseline) speed = ["baseline"];
    else if (!pair || pair.aggregate_speedup === null)
      speed = [
        h("span", { class: "muted" }, "insufficient data"),
        h("small", {}, pair?.insufficient_reason ?? r.error?.split("\n")[0] ?? ""),
      ];
    else
      speed = [
        h("strong", {}, ratioLabel(pair.aggregate_speedup)),
        h(
          "small",
          {},
          `per benchmark: ${ratioLabel(pair.min_speedup)} … ${ratioLabel(pair.max_speedup)}`,
        ),
        pair.unstable_count
          ? h("small", { class: "warn" }, `⚠ ${pair.unstable_count} unstable measurement(s)`)
          : "",
        pair.not_significant_count
          ? h("small", {}, `${pair.not_significant_count} difference(s) not statistically significant`)
          : "",
      ];
    return [
      h("span", {}, r.interpreter, " ", r.status === "ready" ? "" : badge(r.status)),
      r.implementation_version ?? `${r.pinned_version} (pinned)`,
      h(
        "span",
        {},
        r.python_language_version ?? "—",
        differs ? h("small", { class: "warn" }, `⚠ differs from baseline`) : "",
      ),
      r.build_label ?? r.build_variant,
      h("span", {}, ...speed),
      r.id === baseline || !pair ? "—" : `${pair.common} / ${pair.selected}`,
      cover ? `${cover.passed} / ${cover.selected} passed` : "—",
      data.created_at_utc.slice(0, 10),
      data.reliability,
    ];
  });
  return h(
    "section",
    {},
    h("h2", {}, `Overview — ${data.architecture}`),
    h(
      "p",
      {},
      `Geometric mean of per-benchmark speed ratios against ${runtimeName(base)}, measured in the same job. `,
      "“2.00× faster” means half the elapsed time. Each ratio covers only the benchmarks both runtimes passed.",
    ),
    table(
      [
        "Interpreter",
        "Version",
        "Python language",
        "Build",
        "Speed vs baseline",
        "Common / selected",
        "Benchmark coverage",
        "Run date (UTC)",
        "Reliability",
      ],
      rows,
      "Interpreter comparison",
    ),
    h(
      "p",
      { class: "muted" },
      "Benchmark coverage is the share of this selected suite that ran. It is not a measure of Python language compatibility.",
    ),
    skipped.length
      ? h("p", { class: "muted" }, `Not part of this run: ${skipped.map((r) => r.id).join(", ")}.`)
      : "",
  );
}

const minor = (version: string) => version.split(".").slice(0, 2).join(".");

function speedChart(pair: Pair, names: Set<string>): HTMLElement {
  const rows = pair.rows.filter((r) => names.has(r.name));
  const compared = rows
    .filter((r) => r.speedup !== null)
    .sort((a, b) => b.speedup! - a.speedup!);
  const excluded = rows.filter((r) => r.speedup === null);
  const extent = axisExtent(compared.map((r) => r.speedup!));
  const bars = compared.map((r) => {
    const position = logPosition(r.speedup!, extent);
    const width = `${Math.abs(position) * 50}%`;
    const note = rowNote(r);
    const text = `${r.name}: ${ratioLabel(r.speedup)}${note ? ` (${note})` : ""}`;
    return h(
      "li",
      { title: text, "aria-label": text, tabindex: "0" },
      h("span", { class: "label" }, r.name),
      h(
        "span",
        { class: "track" },
        h("span", {
          class: `bar ${position >= 0 ? "faster" : "slower"}`,
          style: `${position >= 0 ? "left" : "right"}:50%;width:${width}`,
        }),
      ),
      h("span", { class: "value" }, `${ratioLabel(r.speedup)}${note ? ` · ${note}` : ""}`),
    );
  });
  return h(
    "figure",
    {},
    h(
      "figcaption",
      {},
      `Log scale from ${extent}× slower (left) to ${extent}× faster (right); the centre line is parity. ` +
        "“not significant”: a Welch t-test (95 %) cannot tell the two samples apart.",
    ),
    compared.length ? h("ul", { class: "chart" }, bars) : h("p", {}, "No comparable benchmark."),
    excluded.length
      ? h(
          "details",
          {},
          h("summary", {}, `${excluded.length} benchmark(s) not compared`),
          h("ul", {}, excluded.map((r) => h("li", {}, `${r.name}: ${r.excluded_reason}`))),
        )
      : "",
  );
}

function detail(c: Context, result: Result | undefined, runtime: Runtime, name: string): HTMLElement {
  const close = (event: Event) => (event.target as HTMLElement).closest("dialog")!.remove();
  const body: (Node | string)[] = [h("h3", {}, `${name} — ${runtimeName(runtime)}`)];
  if (!result) body.push(h("p", {}, "No result recorded."));
  else {
    body.push(h("p", {}, badge(result.status)));
    if (result.status === "passed") {
      const warmups = result.runs.reduce((n, r) => n + r.warmups.length, 0);
      body.push(
        h(
          "p",
          {},
          `Median ${formatTime(result.median, result.unit)}, mean ${formatTime(result.mean, result.unit)} ${dispersion(result)}, ` +
            `MAD ${formatTime(result.mad, result.unit)}. ${result.value_count} values from ${result.runs.length} worker runs ` +
            `(including calibration runs), ${warmups} warmup values excluded.`,
        ),
      );
    }
    if (result.error) body.push(h("pre", {}, result.error));
    const files = [
      result.log_path ? link(dataUrl(result.log_path), "full log") : "",
      result.raw_result_path ? link(dataUrl(result.raw_result_path), "raw pyperf JSON") : "",
      runtime.install_log_path ? link(dataUrl(runtime.install_log_path), "install log") : "",
      c.data.actions_run_url ? link(c.data.actions_run_url, "Actions run") : "",
    ].filter(Boolean) as Node[];
    body.push(h("p", { class: "links" }, files));
  }
  if (runtime.error) body.push(h("pre", {}, runtime.error));
  return h("dialog", {}, ...body, h("button", { type: "button", click: close }, "Close"));
}

export function benchmarks(c: Context): HTMLElement {
  const { data, comparisons, baseline } = c;
  const base = data.runtimes.find((r) => r.id === baseline)!;
  const others = filterRuntimes(data.runtimes, c.filters).filter(
    (r) => r.id !== baseline && r.status !== "skipped",
  );
  const columns = [base, ...others];
  const anyPair = comparisons.pairs.find((p) => p.baseline === baseline);
  const keys = filterNames(data.results, columns.map((r) => r.id), anyPair?.rows ?? [], c.filters);
  const candidate = others.find((r) => r.id === c.candidate) ?? others[0];
  const speedOf = (id: string, name: string) =>
    findPair(comparisons.pairs, baseline, id)?.rows.find((r) => r.name === name)?.speedup ?? null;
  const noteOf = (id: string, name: string) => {
    const row = findPair(comparisons.pairs, baseline, id)?.rows.find((r) => r.name === name);
    return row ? rowNote(row) : "";
  };
  const sorted = [...keys].sort((a, b) => {
    if (c.sort === "name") return a.name.localeCompare(b.name);
    return (speedOf(c.sort, b.name) ?? -1) - (speedOf(c.sort, a.name) ?? -1);
  });
  const header = (id: string, text: string) =>
    h(
      "button",
      {
        type: "button",
        class: "sort",
        "aria-pressed": String(c.sort === id),
        click: () => c.setSort(id),
      },
      `${text}${c.sort === id ? " ↓" : ""}`,
    );
  const rows = sorted.map((key) => [
    key.name,
    ...columns.map((r) => {
      const result = resultFor(data.results, r.id, key);
      const show = (event: Event) => {
        const dialog = detail(c, result, r, key.name) as HTMLDialogElement;
        (event.target as HTMLElement).closest("section")!.append(dialog);
        dialog.addEventListener("close", () => dialog.remove());
        dialog.showModal();
      };
      const content =
        result?.status === "passed"
          ? [
              h("span", {}, `${formatTime(result.median, result.unit)} `),
              h("small", {}, dispersion(result)),
              r.id === baseline ? "" : h("small", {}, ratioLabel(speedOf(r.id, key.name))),
              r.id === baseline ? "" : h("small", {}, noteOf(r.id, key.name)),
            ]
          : [badge(result?.status ?? "not_run")];
      return h("button", { type: "button", class: "cell", click: show }, ...content);
    }),
  ]);
  const picker = h(
    "select",
    { change: (e) => c.setCandidate((e.target as HTMLSelectElement).value) },
    others.map((r) => h("option", { value: r.id, selected: r.id === candidate?.id }, runtimeName(r))),
  );
  const pair = candidate && findPair(comparisons.pairs, baseline, candidate.id);
  return h(
    "section",
    {},
    h("h2", {}, "Per benchmark"),
    h("p", {}, "Median time and relative standard deviation. Select a cell for details and logs. Lower time is better."),
    table(
      [header("name", "Benchmark"), ...columns.map((r) => (r.id === baseline ? `${runtimeName(r)} · baseline` : header(r.id, runtimeName(r))))],
      rows,
      "Benchmark timings",
    ),
    keys.length ? "" : h("p", {}, "No benchmark matches the filters."),
    candidate ? h("h3", {}, "Speed-ups and regressions for ", picker) : "",
    pair ? speedChart(pair, new Set(keys.map((k) => k.name))) : "",
  );
}

export function builds(c: Context): HTMLElement {
  const { data, comparisons } = c;
  const cpython = data.runtimes.filter((r) => r.interpreter === "cpython");
  const rows = cpython.map((r) => {
    const pair = findPair(comparisons.pairs, c.manifest.baseline_id, r.id);
    return [
      r.build_label ?? r.build_variant,
      h("span", {}, badge(r.status === "ready" ? "built" : r.status === "skipped" ? "not validated in this run" : r.status)),
      h("code", {}, r.build_flags.join(" ") || "(no extra flags)"),
      r.id === c.manifest.baseline_id
        ? "baseline"
        : pair?.aggregate_speedup
          ? `${ratioLabel(pair.aggregate_speedup)} (${pair.common}/${pair.selected})`
          : "— no data",
      r.status === "ready"
        ? h(
            "details",
            {},
            h("summary", {}, "toolchain"),
            h("pre", {}, `compiler: ${r.compiler}\nCONFIG_ARGS: ${r.config_args}\nCFLAGS: ${r.cflags}\nLDFLAGS: ${r.ldflags}`),
          )
        : h("small", {}, r.error ?? ""),
    ];
  });
  return h(
    "section",
    {},
    h("h2", {}, "CPython build variants"),
    h("p", {}, "PGO and LTO are independent options. Ratios are against the default build from the same job. A variant that is not requested or fails verification has no figures."),
    table(["Variant", "State", "Configure flags", "Speed vs default", "Evidence"], rows, "CPython builds"),
    h("h2", {}, "Other interpreters"),
    h("p", {}, "Their build variants are their own; they are not equivalent to CPython configure flags."),
    table(
      ["Runtime", "Variant", "Distribution", "Description"],
      data.runtimes.filter((r) => r.interpreter !== "cpython").map((r) => [r.interpreter, r.build_variant, r.distribution, r.build_description ?? ""]),
      "Other builds",
    ),
  );
}

export function history(c: Context): HTMLElement {
  const series = historyFor(c.manifest.history, c.run).filter((s) => {
    const runtime = c.data.runtimes.find((r) => r.id === s.runtime_id);
    return !runtime || filterRuntimes([runtime], { ...c.filters, version: "" }).length > 0;
  });
  const charts = series
    .filter((s) => s.points.filter((p) => p.speedup !== null).length >= 2)
    .map((s) => {
      const extent = axisExtent(s.points.flatMap((p) => (p.speedup === null ? [] : [p.speedup])));
      return h(
        "figure",
        {},
        h("figcaption", {}, `${s.runtime_id} relative to ${s.baseline_id} of the same run`),
        h(
          "ul",
          { class: "chart" },
          s.points.map((p) => {
            const label = `${p.created_at_utc.slice(0, 10)} · ${p.version}`;
            const text = p.speedup === null ? "insufficient data" : `${ratioLabel(p.speedup)} (${p.common}/${p.selected})`;
            const position = p.speedup === null ? 0 : logPosition(p.speedup, extent);
            return h(
              "li",
              { title: `${label}: ${text}; CPU ${p.cpu_model}`, tabindex: "0" },
              h("span", { class: "label" }, label),
              h("span", { class: "track" }, h("span", { class: `bar ${position >= 0 ? "faster" : "slower"}`, style: `${position >= 0 ? "left" : "right"}:50%;width:${Math.abs(position) * 50}%` })),
              h("span", { class: "value" }, text),
            );
          }),
        ),
      );
    });
  return h(
    "section",
    {},
    h("h2", {}, "History"),
    h("p", {}, "Only runs with the same architecture, environment, mode and suite selection share a series. Common benchmark sets and host CPUs can still differ between points."),
    charts.length
      ? charts
      : h("p", { class: "empty" }, "Not enough history yet: at least two comparable runs with an aggregate are needed for this architecture, environment and selection."),
  );
}

export function provenance(c: Context): HTMLElement {
  const { data } = c;
  const facts = (entries: [string, unknown][]) =>
    table(["Field", "Value"], entries.map(([k, v]) => [k, v === null || v === undefined ? "not available" : String(v)]), "Facts");
  const { toolchains, ...machine } = data.machine;
  return h(
    "section",
    {},
    h("h2", {}, "Provenance of this run"),
    h("p", { class: "links" }, link(dataUrl(c.run.results_path), "normalized result set (JSON)"), data.actions_run_url ? link(data.actions_run_url, "Actions run") : ""),
    facts([
      ["run id", data.run_id],
      ["created (UTC)", data.created_at_utc],
      ["source", data.source],
      ["runner class", data.runner_class],
      ["runner label", data.runner_label],
      ["machine id", data.machine_id],
      ["project revision", data.project_revision],
      ["suite", `${data.suite.name} ${data.suite.version} (${data.suite.revision})`],
      ["pyperf", data.suite.pyperf_version],
      ["selection", `${data.suite.selection_id}: ${data.suite.benchmarks.join(", ")}`],
      ["pyperf arguments", data.suite.pyperf_args.join(" ") || "(default settings)"],
      ["CPU affinity", data.measurement?.cpu_affinity ?? "none"],
      [
        "loop counts",
        Object.keys(data.measurement?.loops ?? {}).length
          ? Object.entries(data.measurement!.loops)
              .map(([id, l]) => `${id}: fixed (${l.sha256.slice(0, 12)}, ${l.benchmarks.length} benchmarks)`)
              .join("; ")
          : "calibrated by pyperf in this run",
      ],
    ]),
    h("h3", {}, "Machine"),
    facts([...Object.entries(machine), ...Object.entries(toolchains)]),
    h("h3", {}, "Runtimes"),
    data.runtimes
      .filter((r) => r.status !== "skipped")
      .map((r) =>
        h(
          "details",
          {},
          h("summary", {}, `${runtimeName(r)} — ${r.status}`),
          facts([
            ["revision", r.interpreter_revision],
            ["version string", r.version_string],
            ["source", r.source_url],
            ["sha256", r.source_sha256],
            ["build flags", r.build_flags.join(" ") || "none"],
            ["compiler", r.compiler],
            ["CFLAGS", r.cflags],
            ["warm-up", r.warmup_note],
            ["benchmark environment packages", r.benchmark_packages?.join(", ")],
            ["error", r.error],
          ]),
        ),
      ),
  );
}

export function methodology(repository: string): HTMLElement {
  const points = [
    "Lower elapsed time is better. speed-up = baseline time / candidate time; 2.00× faster means half the time.",
    "The estimator is the median of all pyperf values (warmups excluded). Aggregates are the geometric mean of per-benchmark speed-ups over the benchmarks both runtimes passed, and are withheld below a configured minimum.",
    "Each per-benchmark ratio is screened with a Welch t-test (95 %), adapted from faster-cpython/bench_runner; non-significant differences stay in the aggregate but are labelled. Values from separate processes are not fully independent, so this is a screen, not a calibrated probability.",
    "Ratios are only computed inside one job on one machine. x86-64 and ARM64 timings are never ranked against each other.",
    "GitHub-hosted runners are shared, heterogeneous virtual machines with uncontrolled frequencies. Treat figures as indicative; smoke runs (pyperf --fast) are exploratory.",
    "PyPy and GraalPy need warm-up. pyperf applies its JIT settings, but steady state is not independently verified; short runs may understate or misstate peak performance.",
    "Benchmarks are unmodified upstream pyperformance. Third-party packages may fail to install on some runtimes; that is reported as dependency_error, never as a timing.",
    "Benchmark coverage is not Python language compatibility. Runtimes may implement different Python language versions.",
    "RustPython is not measured yet: it has not been investigated or attempted, which is different from being unsupported.",
  ];
  const links: [string, string][] = [
    ["pyperformance", "https://github.com/python/pyperformance"],
    ["pyperf", "https://pyperf.readthedocs.io/"],
    ["CPython", "https://github.com/python/cpython"],
    ["PyPy", "https://www.pypy.org/"],
    ["GraalPy", "https://github.com/oracle/graalpython"],
    ["RustPython", "https://github.com/RustPython/RustPython"],
  ];
  if (repository) links.unshift(["Project sources", repository]);
  return h(
    "section",
    {},
    h("h2", {}, "Methodology"),
    h("ul", {}, points.map((p) => h("li", {}, p))),
    h("h3", {}, "Links"),
    h("ul", {}, links.map(([text, url]) => h("li", {}, link(url, text)))),
  );
}
