import "./style.css";
import { h } from "./dom.ts";
import { emptyFilters, resolveSelection, unique, type Filters } from "./logic.ts";
import type { Comparisons, Manifest, ResultSet } from "./types.ts";
import * as views from "./views.ts";

const TABS = ["overview", "benchmarks", "builds", "history", "provenance", "methodology"] as const;
type Tab = (typeof TABS)[number];

const repository: string = import.meta.env.VITE_REPOSITORY_URL ?? "";
const params = new URLSearchParams(location.hash.slice(1));
const state = {
  tab: (TABS.find((t) => t === params.get("tab")) ?? "overview") as Tab,
  filters: Object.fromEntries(
    Object.keys(emptyFilters).map((k) => [k, params.get(k) ?? ""]),
  ) as unknown as Filters,
  candidate: params.get("candidate") ?? "",
  sort: "name",
};

const cache = new Map<string, Promise<unknown>>();
function fetchJson<T>(path: string): Promise<T> {
  if (!cache.has(path))
    cache.set(
      path,
      fetch(`data/${path}`, { cache: "no-cache" }).then((response) => {
        if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
        return response.json();
      }),
    );
  return cache.get(path) as Promise<T>;
}

async function loadManifest(): Promise<Manifest | null> {
  const response = await fetch("data/manifest.json", { cache: "no-cache" });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`manifest.json: HTTP ${response.status}`);
  // Some dev servers answer unknown paths with the HTML page instead of a 404.
  if (!response.headers.get("content-type")?.includes("json")) return null;
  return response.json();
}

function save() {
  const next = new URLSearchParams({ tab: state.tab });
  for (const [k, v] of Object.entries(state.filters)) if (v) next.set(k, v);
  if (state.candidate) next.set("candidate", state.candidate);
  history.replaceState(null, "", `#${next}`);
}

function select(
  label: string,
  key: keyof Filters,
  options: [string, string][],
  current: string,
  all?: string,
): HTMLElement {
  const entries: [string, string][] = all ? [["", all], ...options] : options;
  return h(
    "label",
    {},
    label,
    h(
      "select",
      {
        name: key,
        change: (event) => {
          state.filters[key] = (event.target as HTMLSelectElement).value;
          // Narrower choices become invalid when the cohort changes.
          if (key === "arch") state.filters.env = state.filters.run = "";
          if (key === "env") state.filters.run = "";
          render();
        },
      },
      entries.map(([value, text]) => h("option", { value, selected: value === current }, text)),
    ),
  );
}

const pairs = (values: string[]): [string, string][] => values.map((v) => [v, v]);

let generation = 0;
let manifest: Manifest | null = null;

async function render() {
  const mine = ++generation;
  save();
  const view = document.getElementById("view")!;
  const filters = document.getElementById("filters")!;
  document.getElementById("tabs")!.replaceChildren(
    ...TABS.map((tab) =>
      h(
        "button",
        {
          type: "button",
          "aria-current": tab === state.tab ? "page" : "false",
          click: () => {
            state.tab = tab;
            render();
          },
        },
        tab[0].toUpperCase() + tab.slice(1),
      ),
    ),
  );

  const selection = manifest && resolveSelection(manifest.runs, state.filters);
  if (state.tab === "methodology") {
    filters.replaceChildren();
    view.replaceChildren(views.methodology(repository));
    return;
  }
  if (!manifest || !selection?.run) {
    filters.replaceChildren();
    view.replaceChildren(
      h(
        "section",
        { class: "empty" },
        h("h2", {}, "No benchmark results published yet"),
        h("p", {}, "This dashboard only shows measured data. Run the “Benchmark and deploy” workflow (or scripts/run-local.sh) to produce a first result set."),
      ),
    );
    return;
  }

  const run = selection.run;
  const [data, comparisons] = await Promise.all([
    fetchJson<ResultSet>(run.results_path),
    fetchJson<Comparisons>(run.comparisons_path),
  ]);
  if (mine !== generation) return;

  const ready = data.runtimes.filter((r) => r.status === "ready");
  const baseline =
    [state.filters.baseline, manifest.baseline_id].find((id) => ready.some((r) => r.id === id)) ??
    ready[0]?.id;
  const active = data.runtimes.filter((r) => r.status !== "skipped");

  filters.replaceChildren(
    select("Architecture", "arch", pairs(selection.architectures), selection.arch),
    select("Environment", "env", pairs(selection.environments), selection.env),
    select(
      "Run",
      "run",
      selection.runs.map((r) => [r.run_id, `${r.created_at_utc.slice(0, 16).replace("T", " ")} · ${r.mode}${r.has_comparison ? "" : " · no aggregate"}`]),
      run.run_id,
    ),
    select("Baseline", "baseline", pairs(ready.map((r) => r.id)), baseline ?? ""),
    select("Interpreter", "interpreter", pairs(unique(active.map((r) => r.interpreter))), state.filters.interpreter, "All"),
    select("Version", "version", pairs(unique(active.map((r) => r.implementation_version ?? r.pinned_version))), state.filters.version, "All"),
    select("Build variant", "variant", pairs(unique(data.runtimes.map((r) => r.build_variant))), state.filters.variant, "All"),
    h(
      "label",
      {},
      "Benchmark",
      h("input", {
        type: "search",
        value: state.filters.benchmark,
        placeholder: "name contains…",
        change: (event) => {
          state.filters.benchmark = (event.target as HTMLInputElement).value;
          render();
        },
      }),
    ),
    select("Status", "status", pairs(["passed", "failed", "unsupported", "dependency_error", "timeout", "skipped", "not_run"]), state.filters.status, "Any"),
  );

  const context: views.Context = {
    manifest,
    run,
    data,
    comparisons,
    filters: state.filters,
    baseline: baseline ?? manifest.baseline_id,
    candidate: state.candidate,
    sort: state.sort,
    setCandidate: (id) => {
      state.candidate = id;
      render();
    },
    setSort: (id) => {
      state.sort = id;
      render();
    },
  };
  if (!baseline) {
    view.replaceChildren(views.banner(context), h("p", { class: "empty" }, "No runtime could be installed in this run."), views.provenance(context));
    return;
  }
  view.replaceChildren(views.banner(context), views[state.tab](context));
}

function fail(error: unknown) {
  document.getElementById("view")!.replaceChildren(h("p", { class: "empty", role: "alert" }, `Could not load data: ${error}`));
}

window.addEventListener("unhandledrejection", (event) => fail(event.reason));
loadManifest().then((loaded) => {
  manifest = loaded;
  return render();
}, fail);
