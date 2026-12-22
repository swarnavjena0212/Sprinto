"use client";

import { useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import {
  CircleCheck,
  FileUp,
  FlaskConical,
  ListPlus,
  LoaderCircle,
  Radar,
  Trash,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { ErrorState } from "@/components/live/api-states";
import { RecentBatches } from "@/components/discovery/recent-batches";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import { useDataMode } from "@/lib/data-mode";
import type { Tone } from "@/lib/labels";
import {
  extractFromCsv,
  splitInput,
  validateEntries,
  type EntryStatus,
  type ParsedEntry,
} from "@/lib/url-validation";

const MAX_CSV_BYTES = 1_000_000;
const MAX_ENTRIES = 200;

const STATUS_META: Record<EntryStatus, { label: string; tone: Tone }> = {
  valid: { label: "Valid", tone: "positive" },
  invalid: { label: "Invalid", tone: "negative" },
  duplicate: { label: "Duplicate", tone: "warning" },
  already_known: { label: "Already known", tone: "neutral" },
};

interface DemoResult {
  accepted: string[];
  skipped: number;
}

const NO_KNOWN = new Set<string>();

export function DiscoveryForm({ knownDomains }: { knownDomains: string[] }) {
  const router = useRouter();
  const mode = useDataMode();
  const live = mode === "live";
  // In live mode the backend decides what already exists; the sample list is demo-only.
  const sampleKnown = useMemo(() => new Set(knownDomains), [knownDomains]);
  const known = live ? NO_KNOWN : sampleKnown;
  const fileRef = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [raws, setRaws] = useState<string[]>([]);
  const [csvName, setCsvName] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [result, setResult] = useState<DemoResult | null>(null);
  const [usedCsv, setUsedCsv] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [liveError, setLiveError] = useState<ApiError | null>(null);
  // Live mode: when the whole list came from one CSV, the file itself is uploaded so the
  // backend validates its columns and reports problems by line number.
  const [csvFile, setCsvFile] = useState<File | null>(null);

  const entries: ParsedEntry[] = useMemo(() => validateEntries(raws, known), [raws, known]);
  const counts = useMemo(() => {
    const c: Record<EntryStatus, number> = {
      valid: 0,
      invalid: 0,
      duplicate: 0,
      already_known: 0,
    };
    entries.forEach((e) => c[e.status]++);
    return c;
  }, [entries]);

  function addRaws(items: string[], source: string) {
    if (items.length === 0) {
      setFormError(`No websites found in the ${source}.`);
      return;
    }
    const room = MAX_ENTRIES - raws.length;
    if (room <= 0) {
      setFormError(`A submission can hold at most ${MAX_ENTRIES} websites.`);
      return;
    }
    const added = items.slice(0, room);
    setRaws((r) => [...r, ...added]);
    setFormError(null);
    setResult(null);
    setLiveError(null);
    toast.success(`${added.length} website${added.length === 1 ? "" : "s"} added from ${source}`);
    if (added.length < items.length) {
      toast.warning(
        `${items.length - added.length} skipped — limit is ${MAX_ENTRIES} per submission.`,
      );
    }
  }

  function addFromText() {
    setCsvFile(null); // the list is now mixed, so it is submitted as entries rather than as the file
    addRaws(splitInput(text), "pasted text");
    if (splitInput(text).length > 0) setText("");
  }

  async function onCsvSelected(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // allow re-selecting the same file
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setFormError("Please choose a .csv file.");
      return;
    }
    if (file.size > MAX_CSV_BYTES) {
      setFormError("CSV is larger than 1 MB.");
      return;
    }
    setCsvName(file.name);
    setUsedCsv(true);
    setCsvFile(raws.length === 0 ? file : null);
    addRaws(extractFromCsv(await file.text()), file.name);
  }

  async function submitLive() {
    setSubmitting(true);
    setLiveError(null);
    try {
      // Send every entry (or the CSV file itself): the backend is the authority on validity,
      // duplicates and what already exists.
      const res = csvFile
        ? await api.uploadDiscoveryCsv(csvFile)
        : await api.submitDiscovery(raws, usedCsv ? "csv_upload" : "manual_submission");
      const queued = res.summary.created + res.summary.requeued;
      setRaws([]);
      setUsedCsv(false);
      setCsvFile(null);
      toast.success(`${queued} compan${queued === 1 ? "y" : "ies"} queued for website research`, {
        description: "Opening the batch to follow progress.",
      });
      router.push(`/discovery/batches/${res.batch_id}`);
    } catch (err) {
      setLiveError(
        err instanceof ApiError
          ? err
          : new ApiError("network", "Unexpected error while submitting."),
      );
    } finally {
      setSubmitting(false);
    }
  }

  function startDiscovery() {
    if (entries.length === 0) {
      setFormError("Add at least one company website before starting discovery.");
      return;
    }
    if (live) {
      if (counts.valid === 0 && !csvFile) {
        setFormError("None of the websites are valid. Fix or remove the flagged entries.");
        return;
      }
      setFormError(null);
      void submitLive();
      return;
    }
    const accepted = entries.filter((e) => e.status === "valid").map((e) => e.domain!);
    if (accepted.length === 0) {
      setFormError(
        "None of the websites are valid new companies. Fix or remove the flagged entries.",
      );
      return;
    }
    setFormError(null);
    setResult({ accepted, skipped: entries.length - accepted.length });
    toast.success("Demo submission validated", {
      description: `${accepted.length} compan${accepted.length === 1 ? "y" : "ies"} accepted. No research was started.`,
    });
  }

  function reset() {
    setRaws([]);
    setText("");
    setCsvName(null);
    setResult(null);
    setFormError(null);
    setUsedCsv(false);
    setCsvFile(null);
    setLiveError(null);
  }

  return (
    <div className="grid gap-6 xl:grid-cols-5">
      <div className="min-w-0 space-y-6 xl:col-span-2">
        <SectionCard
          title="Add company websites"
          description="Paste URLs or upload a CSV. Both add to the same list."
        >
          <Tabs defaultValue="paste">
            <TabsList className="mb-4">
              <TabsTrigger value="paste">Paste URLs</TabsTrigger>
              <TabsTrigger value="csv">Upload CSV</TabsTrigger>
            </TabsList>

            <TabsContent value="paste" className="space-y-3">
              <Label htmlFor="urls">Websites, one per line or comma-separated</Label>
              <Textarea
                id="urls"
                rows={8}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder={"e.g.\nhttps://acme-saas.example\nwww.northwind.example"}
                className="text-sm font-medium text-slate-900"
              />
              <div className="flex items-center justify-between">
                <span className="text-[13px] font-semibold text-slate-700">
                  {splitInput(text).length} detected
                </span>
                <Button variant="outline" size="sm" onClick={addFromText} disabled={!text.trim()}>
                  <ListPlus /> Add to list
                </Button>
              </div>
            </TabsContent>

            <TabsContent value="csv" className="space-y-3">
              <input
                ref={fileRef}
                type="file"
                accept=".csv,text/csv"
                onChange={onCsvSelected}
                className="hidden"
                id="csv-input"
              />
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                className="flex w-full flex-col items-center rounded-lg border border-dashed px-4 py-8 text-center transition-colors hover:border-indigo-300 hover:bg-indigo-50/40"
              >
                <FileUp className="size-6 text-slate-500" />
                <span className="mt-2 text-sm font-medium">Choose a CSV file</span>
                <span className="mt-1 text-[13px] font-medium text-slate-600">
                  {live ? (
                    <>
                      Needs a header column named <code>website</code>, <code>url</code> or{" "}
                      <code>domain</code>. Max 1 MB, 200 rows.
                    </>
                  ) : (
                    <>
                      Uses a column named <code>website</code>, <code>url</code> or{" "}
                      <code>domain</code>, otherwise the first column. Max 1 MB.
                    </>
                  )}
                </span>
              </button>
              {csvName && (
                <p className="text-[13px] font-medium text-slate-600">
                  Last file: <span className="font-medium text-slate-700">{csvName}</span>
                </p>
              )}
            </TabsContent>
          </Tabs>

          {formError && (
            <p role="alert" className="mt-4 rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">
              {formError}
            </p>
          )}
        </SectionCard>

        {!live && (
          <div className="rounded-2xl bg-amber-500/[0.08] p-4 text-sm text-amber-900">
            <div className="flex items-center gap-2 font-medium">
              <FlaskConical className="size-4" /> Demo mode — nothing is stored
            </div>
            <p className="mt-1 text-amber-900/80">
              Validation runs in the browser against the sample workspace. Starting discovery only
              shows a demo confirmation. Switch to Live mode (top bar) to save companies.
            </p>
          </div>
        )}
      </div>

      <div className="min-w-0 space-y-6 xl:col-span-3">
        <SectionCard
          title={`Submission list (${entries.length})`}
          description={
            entries.length > 0
              ? `${counts.valid} valid · ${counts.invalid} invalid · ${counts.duplicate} duplicate${live ? "" : ` · ${counts.already_known} already known`}${live ? " · the backend checks the workspace on submit" : ""}`
              : "Websites you add will be validated here."
          }
          action={
            entries.length > 0 && (
              <Button variant="ghost" size="sm" onClick={reset}>
                <Trash /> Clear all
              </Button>
            )
          }
        >
          {entries.length === 0 ? (
            <div className="flex flex-col items-center py-10 text-center">
              <Radar className="size-6 text-slate-300" />
              <p className="mt-2 text-sm font-semibold text-slate-600">No websites added yet.</p>
            </div>
          ) : (
            <ul className="max-h-96 divide-y overflow-y-auto rounded-lg border">
              {entries.map((e, i) => {
                const meta = STATUS_META[e.status];
                return (
                  <li key={`${e.raw}-${i}`} className="flex items-center gap-3 px-3 py-2">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-mono text-[13px]">{e.domain ?? e.raw}</p>
                      <p className="truncate text-xs font-medium text-slate-600">
                        {e.domain && e.domain !== e.raw ? `${e.raw} · ` : ""}
                        {e.message}
                      </p>
                    </div>
                    <StatusBadge label={meta.label} tone={meta.tone} />
                    <Button
                      variant="ghost"
                      size="icon-xs"
                      aria-label={`Remove ${e.raw}`}
                      onClick={() => {
                        setRaws((r) => r.filter((_, j) => j !== i));
                        setResult(null);
                      }}
                    >
                      <X />
                    </Button>
                  </li>
                );
              })}
            </ul>
          )}

          <div className="mt-4 flex items-center justify-end gap-3">
            {mode !== null && (
              <span className="text-[13px] font-semibold text-slate-700">
                {live
                  ? csvFile
                    ? `Uploads ${csvFile.name} to the backend`
                    : "Will be saved and researched"
                  : "Demo — nothing is saved"}
              </span>
            )}
            <Button onClick={startDiscovery} disabled={submitting || mode === null}>
              {submitting ? <LoaderCircle className="animate-spin" /> : <Radar />}
              {submitting ? "Submitting…" : "Start Discovery"}
            </Button>
          </div>
        </SectionCard>

        {liveError && (
          <ErrorState
            error={liveError}
            onRetry={raws.length > 0 ? () => void submitLive() : undefined}
          />
        )}

        {live && <RecentBatches />}

        {result && !live && (
          <section aria-live="polite" className="rounded-2xl bg-emerald-500/[0.08] p-5">
            <div className="flex items-center gap-2">
              <CircleCheck className="size-5 text-emerald-600" />
              <h2 className="text-sm font-semibold">Demo submission validated</h2>
              <span className="rounded border border-dashed border-amber-400 bg-white px-1.5 text-[11px] font-semibold tracking-wide text-amber-800 uppercase">
                Demo
              </span>
            </div>
            <p className="mt-2 text-sm text-slate-700">
              {result.accepted.length} compan
              {result.accepted.length === 1 ? "y" : "ies"} would be queued for discovery
              {result.skipped > 0 &&
                `; ${result.skipped} entr${result.skipped === 1 ? "y was" : "ies were"} skipped`}
              . No research was started, nothing was stored, and no AI agent ran.
            </p>
            <ul className="mt-3 flex flex-wrap gap-1.5">
              {result.accepted.map((d) => (
                <li key={d} className="rounded-md border bg-white px-2 py-0.5 font-mono text-xs">
                  {d}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
