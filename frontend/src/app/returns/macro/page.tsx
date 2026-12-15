"use client";

/**
 * Return Forecasts > Macro: the economy the views were scored in, and how
 * their value and carry have moved with it.
 *
 * Five themes - inflation, growth, financial conditions, interest rates, the
 * equity market - month by month since 2000, each variable a tile with its
 * line, read by region (one region's five themes) or by topic (one theme's
 * measures across the four regions, side by side). Below them the scorecard's
 * two macro inputs as a path through the growth x inflation plane, and a
 * table of every view's value and carry input against every variable: one
 * correlation per cell, tinted only where it clears the band two unrelated
 * series of that persistence would reach by chance. A cell opens into the two
 * series on one time axis and as a scatter.
 *
 * Everything here is stored with a relative-value run (backend/pipeline/
 * macro.py), so the page shows the same run - the same month, the same
 * assumptions - as the scorecard. Nothing on it is a forecast, and nothing in
 * the scores reads the macro releases shown.
 */

import { ReactNode, useEffect, useMemo, useState } from "react";
import { MetricCard, MetricStrip, alignFor } from "@/components/MetricCard";
import { ChartSkeleton, Panel } from "@/components/Chart";
import { InfoTip } from "@/components/InfoTip";
import { LicenceNotes, Toggle } from "@/components/returns/shared";
import { fz, regimeOf } from "@/components/returns/RelativeValue";
import {
  ComovementTable, ComoveScatter, MacroByTopic, MacroDashboard, Mode, Pick_, RegimePath, SignalAgainstMacro,
  THEME_COLOUR, fmtChange, fmtLevel, monthLabel, regionOf, regionTable, regionsOf, strongest, topicRows,
} from "@/components/returns/Macro";
import { RegionFlag, ThemeIcon } from "@/components/returns/MacroSymbols";
import { MacroHistory, MacroPage, MacroRegion, MacroTheme, MacroVariable, RvJob, api } from "@/lib/api";
import { MACRO_METRICS as MM } from "@/lib/macroMetrics";
import { usePublishSnapshot } from "@/lib/chat-context";

const REGION_IDS: readonly MacroRegion[] = ["us", "eu", "jp", "em"];
const THEME_IDS: readonly MacroTheme[] = ["inflation", "growth", "conditions", "rates", "equity"];

/** The headline of a theme is its first variable in the region; the two after
 *  it are quoted under it. The by-topic strip reads the same headlines, so a
 *  card shows the same number whichever way the page is read. */
function headlines(history: MacroHistory, region: MacroRegion) {
  return history.themes.map((t) => {
    const vars = history.variables.filter((v) => v.theme === t.id && regionOf(v) === region);
    const gap = history.gaps?.find((g) => g.region === region && g.theme === t.id);
    return { theme: t, head: vars[0] as MacroVariable | undefined, subs: vars.slice(1, 3), gap };
  });
}

/** One headline card: a theme in a region. */
function HeadlineCard({
  label, head, subs, gap, index, perRow,
}: ReturnType<typeof headlines>[number] & { label: string; index: number; perRow: number }) {
  return (
    <MetricCard align={alignFor(index, perRow)}
                label={`${label}${head ? ` · ${head.short}` : ""}`}
                value={head ? fmtLevel(head.now?.value, head) : "—"}
                sub={head ? <>{fmtChange(head.now?.chg_12m, head)} in 12M · {monthLabel(head.now?.as_of)}
                  <br />{subs.map((x) => `${x.short} ${fmtLevel(x.now?.value, x)}`).join(" · ")}</>
                  : gap ? "no current source" : "not stored yet"} />
  );
}

/** A tab of the selection panel, with its flag or symbol. */
function Tab({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button role="tab" aria-selected={on} onClick={onClick}
            className={"inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-[12px] transition " + (on
              ? "bg-navy font-medium text-white" : "text-navy hover:bg-lineSoft/60")}>
      {children}
    </button>
  );
}

export default function MacroPageView() {
  const [page, setPage] = useState<MacroPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<RvJob | null>(null);
  const running = job?.status === "running";
  const [mode, setMode] = useState<Mode>("changes");
  const [scale, setScale] = useState<"raw" | "z">("raw");
  const [pick, setPick] = useState<Pick_ | null>(null);
  const [region, setRegion] = useState<MacroRegion>("us");
  // Read by region (the default) or by topic. In the topic view the panels
  // below the tiles keep a region: the one of the tile last clicked.
  const [topic, setTopic] = useState<MacroTheme | null>(null);

  // The region or topic is in the hash (#eu, #jp, #em, #inflation, #rates...),
  // so a link can open on it. A change of hash alone does not remount the page,
  // so it is listened for too.
  useEffect(() => {
    const read = () => {
      const h = window.location.hash.slice(1);
      if (THEME_IDS.includes(h as MacroTheme)) { setTopic(h as MacroTheme); return; }
      setTopic(null);
      setRegion(REGION_IDS.includes(h as MacroRegion) ? h as MacroRegion : "us");
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  const chooseRegion = (r: MacroRegion) => {
    setRegion(r);
    setTopic(null);
    window.history.replaceState(null, "", r === "us" ? " " : `#${r}`);
    requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  };
  const chooseTopic = (t: MacroTheme) => {
    setTopic(t);
    window.history.replaceState(null, "", `#${t}`);
    requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  };

  const load = () =>
    api.rvMacro()
      .then((p) => setPage(p))
      .catch((e) => setError(String(e.message ?? e)))
      .finally(() => setLoading(false));
  useEffect(() => { load(); }, []);

  const history = page?.history ?? null;

  // Open on the first view's value against whatever in the region it has moved
  // with most clearly, the region's first variable if nothing clears its band.
  // Switching region keeps the view and signal and picks again among the new
  // region's variables.
  useEffect(() => {
    if (!history) return;
    const inRegion = history.variables.filter((v) => regionOf(v) === region);
    if (pick && inRegion.some((v) => v.id === pick.variable)) return;
    const row = pick ?? history.comovement.rows[0];
    if (!row || !inRegion.length) return;
    const top = strongest(history, region, "changes", row.view, row.signal, 1)[0];
    setPick({ view: row.view, signal: row.signal, variable: top?.v.id ?? inRegion[0].id });
  }, [history, pick, region]);

  // Re-run with the stored run's assumptions, so a reader who changed the
  // weights on the scorecard does not find them reset by visiting this page.
  const rerun = async () => {
    setError(null);
    try {
      const d = await api.rvDefaults();
      const keep: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(page?.assumptions ?? {})) {
        if (k in d.assumptions && JSON.stringify(v) !== JSON.stringify(d.assumptions[k])) keep[k] = v;
      }
      const { job_id } = await api.rvRun(Object.keys(keep).length ? keep : null);
      setJob({ job_id, status: "running", elapsed: 0, messages: [], result: null, error: null });
    } catch (e: any) {
      setError(String(e.message ?? e));
    }
  };

  useEffect(() => {
    if (!job || job.status !== "running") return;
    const t = setTimeout(async () => {
      try {
        const j = await api.rvGet(job.job_id);
        setJob(j);
        if (j.status === "succeeded") { setPick(null); load(); }
        if (j.status === "failed") setError(j.error);
      } catch (e: any) {
        setError(String(e.message ?? e));
        setJob(null);
      }
    }, 1000);
    return () => clearTimeout(t);
  }, [job]);

  const byId = useMemo(() => Object.fromEntries((history?.variables ?? []).map((v) => [v.id, v])),
                       [history]);
  const regime = page ? regimeOf(page.macro) : null;
  const pickedView = history && pick ? history.views.find((v) => v.id === pick.view) : undefined;
  const pickedVar = pick ? byId[pick.variable] : undefined;
  const top = history && pick ? strongest(history, region, mode, pick.view, pick.signal, 6) : [];
  const regions = history ? regionsOf(history) : [];
  const regionLabel = regions.find((r) => r.id === region)?.label ?? "United States";
  // A run stored before the regions has the US alone: nothing to set side by side.
  const byTopic = topic !== null && regions.length > 1;
  const topicLabel = byTopic ? history?.themes.find((t) => t.id === topic)?.label ?? topic : null;

  usePublishSnapshot(page && history ? {
    page_is: "Return Forecasts > Macro: macro variables since 2000 by region (US, euro area, Japan, "
      + "emerging markets) or by topic across the regions, beside the scorecard views' value and carry",
    run_id: page.run_id, data_as_of: page.data_as_of,
    view_by: byTopic ? "topic" : "region",
    topic_shown: topicLabel,
    topic_rows: byTopic ? topicRows(history, topic!).map(({ row, vars }) => ({
      measure: row.label, note: row.note ?? null,
      regions: Object.fromEntries(regions.map((r) => [r.label, vars[r.id]?.id ?? "not available"])) })) : null,
    region_shown: byTopic ? `${regionLabel} (the panels below the tiles)` : regionLabel,
    regime: regime?.label ?? null,
    growth_momentum_z: page.macro.growth.z, inflation_momentum_z: page.macro.inflation.z,
    // Every region's latest readings, so a question about another region than
    // the one on screen can still be answered; licensed Barclays levels are left
    // out, as in the relative-value summary.
    variables: history.variables.filter((v) => v.licence !== "barclays").map((v) => ({
      region: regionOf(v), id: v.id, label: v.label, theme: v.theme, unit: v.unit,
      now: v.now?.value ?? null, as_of: v.now?.as_of ?? null, change_12m: v.now?.chg_12m ?? null,
      percentile_since_start: v.now?.pct ?? null })),
    gaps: history.gaps ?? [],
    views: page.views.map((v) => ({ id: v.id, label: v.label, score: v.score, stance: v.stance,
                                    value_z: v.value_z, carry_z: v.carry_z })),
    correlation_mode: mode === "changes" ? `${history.comovement.change_months}-month changes` : "levels",
    selected: pick && pickedVar ? {
      view: pick.view, signal: pick.signal, variable: pickedVar.label,
      moved_most_with: top.map((t) => ({ variable: t.v.label, rho: t.rho, noise_band: t.band })),
    } : null,
  } : null);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-[12px] font-medium text-navy">Macro</span>
        <span className="text-[11px] text-muted">
          The economy beside the views: inflation, growth, financial conditions, rates and the equity
          market
          {page && <> · data to {page.data_as_of} · relative-value run {page.run_id} on{" "}
            {page.created_at.slice(0, 10)}</>}
          {!page && !loading && " · no run yet"}
        </span>
        <button className="btn ml-auto min-w-[150px]" onClick={rerun} disabled={running || loading}
                title="Re-scores the views with the latest run's assumptions and rebuilds this history">
          {running ? `Scoring… ${Math.round(job!.elapsed)}s` : "Re-run scores"}
        </button>
      </div>

      {error && <div className="rounded border border-fail/30 bg-fail/5 p-3 text-[12px] text-fail">{error}</div>}
      {running && job!.messages.length > 0 && (
        <div className="rounded border border-line bg-white p-2 text-[11px] text-muted">
          {job!.messages[job!.messages.length - 1]}</div>
      )}

      {loading && <Panel title="Macro"><ChartSkeleton height={360} /></Panel>}
      {!loading && !page && !running && (
        <Panel title="No scores yet">
          <p className="text-[12px]">The macro history is stored with a relative-value run, and none has
            been run. Re-run the scores; it takes a few seconds.</p>
        </Panel>
      )}
      {!loading && page && !history && !running && (
        <Panel title="This run predates the macro history">
          <p className="text-[12px]">Relative-value run {page.run_id} was stored before the macro history
            was added to it. Re-run the scores - with the same assumptions - to build it; it takes a few
            seconds.</p>
        </Panel>
      )}

      {page && history && (
        <>
          {regions.length > 1 && (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <div className="flex items-center gap-2">
                <span className="label">By region</span>
                <div role="tablist" aria-label="Region" className="inline-flex rounded border border-line bg-white p-0.5">
                  {regions.map((r) => (
                    <Tab key={r.id} on={!byTopic && region === r.id} onClick={() => chooseRegion(r.id)}>
                      <RegionFlag region={r.id} onDark={!byTopic && region === r.id} />{r.label}
                    </Tab>
                  ))}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <span className="label">By topic</span>
                <div role="tablist" aria-label="Topic" className="inline-flex rounded border border-line bg-white p-0.5">
                  {history.themes.map((t) => (
                    <Tab key={t.id} on={byTopic && topic === t.id} onClick={() => chooseTopic(t.id)}>
                      <ThemeIcon theme={t.id}
                                 style={byTopic && topic === t.id ? undefined : { color: THEME_COLOUR[t.id] }} />
                      {t.label}
                    </Tab>
                  ))}
                </div>
              </div>
              <span className="text-[11px] text-muted">
                {byTopic
                  ? history.themes.find((t) => t.id === topic)?.note
                  : regions.find((r) => r.id === region)?.note}
              </span>
            </div>
          )}

          {byTopic ? (
            <>
              <div className="grid grid-cols-2 gap-2 overflow-visible lg:grid-cols-4">
                {regions.map((r, i) => {
                  const h = headlines(history, r.id).find((x) => x.theme.id === topic)!;
                  return <HeadlineCard key={r.id} {...h} label={r.label} index={i} perRow={4} />;
                })}
              </div>
              <MacroByTopic history={history} theme={topic!} selected={pick?.variable ?? null}
                            onSelect={(id) => {
                              const v = byId[id];
                              if (v) setRegion(regionOf(v));
                              setPick((p) => (p ? { ...p, variable: id } : p));
                            }} />
            </>
          ) : (
            <>
              <MetricStrip>
                {headlines(history, region).map((h, i) => (
                  <HeadlineCard key={h.theme.id} {...h} label={h.theme.label} index={i} perRow={5} />
                ))}
              </MetricStrip>

              <MacroDashboard history={history} region={region} selected={pick?.variable ?? null}
                              onSelect={(id) => setPick((p) => (p ? { ...p, variable: id } : p))} />
            </>
          )}

          <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <RegimePath history={history} region={region} regime={regime} />
            <ScorecardNow page={page} history={history} pick={pick}
                          onPick={(view, signal) => setPick((p) => (p ? { ...p, view, signal } : p))} />
          </div>

          <Panel title={`Value and carry against the macro: ${regionLabel}`}
                 actions={<div className="flex items-center gap-2">
                   <InfoTip metric={MM.comovement} />
                   <Toggle label="Correlate" value={mode} onChange={setMode}
                           options={[["changes", `${history.comovement.change_months}-month changes`],
                                     ["levels", "levels"]] as const} />
                 </div>}
                 caption={<>Each cell is the correlation of a view&apos;s value or carry input with a macro
                   variable of the region above over the months both have since {history.start.slice(0, 4)};
                   every view is set against every region, so the US-vs-Europe and US-vs-Japan views can be
                   read against either side. Tinted cells clear the
                   noise band<InfoTip metric={MM.band} /> two unrelated series of the same persistence would
                   reach by chance; pale ones do not. Twelve-month changes ask whether the two rose and fell
                   together; levels whether they sat high together, which slow series do by accident far more
                   often - their band is wider. Click a cell to open it below.</>}>
            <ComovementTable page={page} history={history} region={region} mode={mode}
                             pick={pick ?? { view: "", signal: "value", variable: "" }}
                             onPick={setPick} />

            {pick && pickedView && pickedVar && (
              <div className="mt-4 border-t border-lineSoft pt-3">
                <CellHeader history={history} region={region} mode={mode} pick={pick} viewLabel={pickedView.label}
                            variableLabel={pickedVar.label} />
                <div className="mt-2 grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
                  <div>
                    <div className="mb-1 flex items-center justify-between gap-2">
                      <span className="label">Over time</span>
                      <Toggle label="Scale" value={scale} onChange={setScale}
                              options={[["raw", "inputs"], ["z", "scorecard z"]] as const} />
                    </div>
                    <SignalAgainstMacro history={history} view={pickedView} signal={pick.signal}
                                        variable={pickedVar} scale={scale} />
                  </div>
                  <div>
                    <div className="mb-1 label">
                      {mode === "changes" ? `${history.comovement.change_months}-month changes` : "Levels"},
                      one dot a month</div>
                    <ComoveScatter history={history} view={pickedView} signal={pick.signal}
                                   variable={pickedVar} mode={mode} />
                  </div>
                </div>
                <MovedWith items={top} signal={pick.signal} viewLabel={pickedView.label} mode={mode}
                           months={history.comovement.change_months}
                           onPick={(id) => setPick({ ...pick, variable: id })} />
              </div>
            )}
          </Panel>

          <Panel title="Read with care">
            <ul className="list-disc space-y-0.5 pl-4 text-[11.5px] leading-snug text-muted">
              {history.notes.map((n, i) => <li key={i}>{n}</li>)}
            </ul>
          </Panel>
          {history.licences && <LicenceNotes licences={history.licences} />}
        </>
      )}
    </div>
  );
}

/** The scorecard beside the regime: each view's score and the four z's, so the
 *  macro below is read against what the views say today. */
function ScorecardNow({
  page, history, pick, onPick,
}: {
  page: MacroPage;
  history: MacroHistory;
  pick: Pick_ | null;
  onPick: (view: string, signal: "value" | "carry") => void;
}) {
  const has = new Set(history.comovement.rows.map((r) => `${r.view}:${r.signal}`));
  const tint = (z: number | null) => {
    if (z === null || !isFinite(z)) return {};
    const a = Math.min(Math.abs(z) / 2, 1) * 0.3;
    return { backgroundColor: `rgba(${z > 0 ? "47,77,115" : "194,112,61"},${a.toFixed(3)})` };
  };
  return (
    <Panel title="The scorecard views today"
           caption={<>Each view&apos;s four signals and score from the same run, as on the Relative Value
             page. Value and carry are what the table below sets against the macro; click either to open its
             row. The macro column is the regime on the left, signed by each pair&apos;s exposure.</>}>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse">
          <thead>
            <tr>
              <th className="th">View</th>
              <th className="th text-right">Value</th>
              <th className="th text-right">Carry</th>
              <th className="th text-right">Trend</th>
              <th className="th text-right">Macro</th>
              <th className="th text-right">Score</th>
              <th className="th">Stance</th>
            </tr>
          </thead>
          <tbody>
            {page.views.map((v) => (
              <tr key={v.id} className={"border-t border-lineSoft " + (pick?.view === v.id ? "bg-white" : "")}>
                <td className="cell whitespace-nowrap font-sans text-[11.5px]">{v.label}</td>
                {(["value", "carry"] as const).map((k) => {
                  const z = k === "value" ? v.value_z : v.carry_z;
                  const on = pick?.view === v.id && pick.signal === k;
                  return (
                    <td key={k} className="cell text-right" style={tint(z)}>
                      {has.has(`${v.id}:${k}`)
                        ? <button onClick={() => onPick(v.id, k)}
                                  className={"underline decoration-dotted underline-offset-2 hover:text-navy "
                                    + (on ? "font-semibold text-navy decoration-solid" : "")}>{fz(z)}</button>
                        : fz(z)}
                    </td>
                  );
                })}
                <td className="cell text-right" style={tint(v.trend_z)}>{fz(v.trend_z)}</td>
                <td className="cell text-right" style={tint(v.macro_z)}>{fz(v.macro_z)}</td>
                <td className="cell text-right font-semibold" style={tint(v.score)}>{fz(v.score)}</td>
                <td className="cell whitespace-nowrap font-sans text-[11px] text-muted">{v.stance}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function CellHeader({
  history, region, mode, pick, viewLabel, variableLabel,
}: {
  history: MacroHistory;
  region: MacroRegion;
  mode: Mode;
  pick: Pick_;
  viewLabel: string;
  variableLabel: string;
}) {
  const cm = history.comovement;
  const rt = regionTable(history, region);
  const i = cm.rows.findIndex((r) => r.view === pick.view && r.signal === pick.signal);
  const j = rt.cols.indexOf(pick.variable);
  const cell = (m: Mode) => (i < 0 || j < 0 ? null : {
    rho: rt[m].rho[i][j], band: rt[m].band[i][j], n: rt[m].n[i][j], n_eff: rt[m].n_eff[i][j] });
  const a = cell(mode), b = cell(mode === "changes" ? "levels" : "changes");
  const view = history.views.find((v) => v.id === pick.view);
  const sig = view?.[pick.signal];
  const say = (c: ReturnType<typeof cell>, what: string) => {
    if (!c || c.rho === null) return <>{what}: too few shared months</>;
    const clear = c.band !== null && Math.abs(c.rho) > c.band;
    return <>{what}: <b className={clear ? "text-navy" : "text-muted"}>ρ {fz(c.rho)}</b>
      {" "}({clear ? "clear of" : "inside"} ±{c.band?.toFixed(2)}, {c.n} months, n_eff {c.n_eff})</>;
  };
  return (
    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
      <div className="text-[13px] font-semibold text-navy">
        {viewLabel}, {pick.signal} <span className="font-normal text-muted">against</span> {variableLabel}
      </div>
      <div className="text-[11px] text-muted">
        {say(a, mode === "changes" ? `${cm.change_months}-month changes` : "levels")}
        {" · "}
        {say(b, mode === "changes" ? "levels" : `${cm.change_months}-month changes`)}
      </div>
      {sig?.label && (
        <div className="w-full text-[10.5px] text-muted">
          The {pick.signal} input is {sig.label}{sig.how ? ` - ${sig.how}` : ""}.
        </div>
      )}
    </div>
  );
}

/** A sentence per variable the signal has moved with most clearly. */
function MovedWith({
  items, signal, viewLabel, mode, months, onPick,
}: {
  items: ReturnType<typeof strongest>;
  signal: string;
  viewLabel: string;
  mode: Mode;
  months: number;
  onPick: (id: string) => void;
}) {
  return (
    <div className="mt-3 rounded border border-lineSoft bg-white px-3 py-2">
      <div className="label mb-1">
        What {viewLabel.toLowerCase()} {signal} has moved with most clearly,{" "}
        {mode === "changes" ? `${months}-month changes` : "levels"}</div>
      {items.length === 0 ? (
        <p className="text-[11.5px] text-muted">No macro variable clears its noise band against this
          input{mode === "levels" ? " in levels; twelve-month changes keep more independent months" : ""}.</p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {items.map(({ v, rho, band }) => (
            <button key={v.id} onClick={() => onPick(v.id)}
                    className="rounded border border-line bg-panel px-2 py-0.5 text-[11px] text-navy
                               hover:border-navy2"
                    title={`ρ ${rho.toFixed(2)}, band ±${band.toFixed(2)}`}>
              <span className="mr-1 inline-block h-2 w-2 rounded-full align-middle"
                    style={{ background: THEME_COLOUR[v.theme] }} />
              {v.label} <span className="font-mono">{fz(rho)}</span>
              <span className="ml-1 text-muted">{rho > 0 ? "together" : "opposite"}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
