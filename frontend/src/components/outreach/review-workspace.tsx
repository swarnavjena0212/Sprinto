"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  CircleAlert,
  ExternalLink,
  History,
  LoaderCircle,
  Lock,
  Mail,
  PenLine,
  RotateCcw,
  Send,
  ShieldCheck,
  ThumbsUp,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { EmptyState, ErrorState, LoadingState } from "@/components/live/api-states";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import { EMAIL_STATUS_META, OUTREACH_EVENT_LABEL, OUTREACH_STATUS_META } from "@/lib/api/labels";
import type { DraftDetail, EmailLookup } from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { DiffView } from "./diff-view";
import { DraftLoopTrace } from "./draft-loop-trace";
import { DisagreementPanel, InterventionNote } from "./disagreement-panel";
import { Segmented } from "./segmented";

const FIELD =
  "rounded-xl border-0 bg-black/[0.04] px-3.5 text-[15px] shadow-none focus-visible:bg-white focus-visible:ring-4 focus-visible:ring-indigo-600/20";

function errorText(err: unknown, fallback: string) {
  return err instanceof ApiError ? err.message : fallback;
}

export function ReviewWorkspace({ id }: { id: string }) {
  const [nonce, setNonce] = useState(0);
  const loaded = useApi(`draft:${id}:${nonce}`, (s) => api.getDraft(id, s));
  const [override, setOverride] = useState<{ nonce: number; draft: DraftDetail } | null>(null);
  const draft = override && override.nonce === nonce ? override.draft : loaded.data;
  const reload = () => {
    setOverride(null);
    setNonce((n) => n + 1);
  };
  const apply = (d: DraftDetail) => setOverride({ nonce, draft: d });

  // Opening an awaiting draft starts the review (recorded in its history).
  const started = useRef(false);
  useEffect(() => {
    if (!draft || started.current || draft.status !== "awaiting_review") return;
    started.current = true;
    api.startReview(id).then(
      (d) => setOverride({ nonce, draft: d }),
      () => undefined, // the draft still loads; the status just stays "awaiting review"
    );
  }, [draft, id, nonce]);

  if (loaded.status === "loading" && !draft) return <LoadingState />;
  if (loaded.status === "error" && !draft)
    return <ErrorState error={loaded.error} onRetry={loaded.reload} />;
  if (!draft) return null;

  const meta = OUTREACH_STATUS_META[draft.status];
  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <Link
          href="/outreach"
          className="inline-flex items-center gap-1.5 text-sm text-slate-500 hover:text-slate-900"
        >
          <ArrowLeft className="size-3.5" /> Emails
        </Link>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="mb-1 flex items-center gap-2 text-[13px] font-medium text-slate-500">
              <Mail className="size-3.5" /> First email
            </p>
            <h1 className="text-[32px] leading-tight font-semibold tracking-[-0.025em] text-slate-900">
              {draft.company_name}
            </h1>
            <p className="mt-1 text-[15px] text-slate-500">
              To {draft.recipient.name}
              {draft.recipient.title ? `, ${draft.recipient.title}` : ""}
            </p>
          </div>
          <StatusBadge label={meta.label} tone={meta.tone} className="self-start sm:self-auto" />
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <RecipientCard draft={draft} />
        <DecisionCard draft={draft} onChanged={apply} onReload={reload} />
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <OriginalCard draft={draft} />
        <EditorCard
          key={`${draft.id}:${draft.current.version_id}`}
          draft={draft}
          onSaved={apply}
          onReload={reload}
        />
      </div>

      <ComparisonSection draft={draft} />
      <DraftLoopTrace draft={draft} />
      <HistoryCard draft={draft} />
    </div>
  );
}

// ---------------------------------------------------------------------------- recipient

function RecipientCard({ draft }: { draft: DraftDetail }) {
  const r = draft.recipient;
  const email = r.email_status ? EMAIL_STATUS_META[r.email_status] : null;
  return (
    <SectionCard title="Recipient" description="Fixed when the draft was written.">
      <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-4 gap-y-2.5 text-[14px]">
        <dt className="text-slate-500">Company</dt>
        <dd>
          <Link
            href={`/companies/${draft.company_id}`}
            className="font-medium text-indigo-700 hover:underline"
          >
            {draft.company_name}
          </Link>{" "}
          <span className="text-slate-400">{draft.domain}</span>
        </dd>
        <dt className="text-slate-500">Contact</dt>
        <dd className="font-medium text-slate-900">{r.name}</dd>
        <dt className="text-slate-500">Designation</dt>
        <dd className="text-slate-800">{r.title ?? "Not stated"}</dd>
        <dt className="text-slate-500">Email</dt>
        <dd className="flex flex-wrap items-center gap-2">
          {r.email ? (
            <span className="font-medium break-all text-slate-900">{r.email}</span>
          ) : (
            <span className="text-slate-500">No address found</span>
          )}
          {email && <StatusBadge label={email.label} tone={email.tone} />}
        </dd>
      </dl>
      {r.current_email && (
        <p className="mt-3 rounded-2xl bg-amber-500/[0.08] px-3 py-2 text-[12.5px] text-amber-900">
          The contact’s address is now {r.current_email}. This draft stays addressed to the one
          above; generate a new draft to use the new address.
        </p>
      )}
      <EmailLookupNote lookup={draft.generation_details.email_lookup} />
    </SectionCard>
  );
}

const LOOKUP_STEP: Record<string, string> = {
  email_finder: "Hunter Email Finder",
  email_verifier: "Hunter Email Verifier",
  error: "Hunter.io",
};

function lookupLine(s: NonNullable<EmailLookup["steps"]>[number]): string {
  if (s.operation === "email_verifier") return `returned “${s.provider_status ?? "no result"}”`;
  if (s.outcome === "found") return "found a public address on the company’s domain";
  if (s.outcome === "skipped") return "skipped — an address was already stored";
  return s.note ?? s.outcome ?? "no result";
}

/** What Hunter.io did for this recipient before the draft was written. */
function EmailLookupNote({ lookup }: { lookup?: EmailLookup }) {
  if (!lookup) return null;
  return (
    <div className="mt-3 rounded-2xl bg-slate-50 px-3 py-2.5 text-[12.5px] text-slate-600">
      <p className="mb-1 font-medium text-slate-700">Email lookup</p>
      {!lookup.configured ? (
        <p>{lookup.note}</p>
      ) : (
        <ul className="space-y-0.5">
          {(lookup.steps ?? []).map((s, i) => (
            <li key={i}>
              {LOOKUP_STEP[s.operation] ?? s.operation}: {lookupLine(s)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------- original (immutable)

function OriginalCard({ draft }: { draft: DraftDetail }) {
  const o = draft.original;
  const cited = draft.generation_details.cited_evidence ?? [];
  return (
    <SectionCard
      title={
        <span className="flex items-center gap-2">
          <Lock className="size-4 text-slate-400" />{" "}
          {o.provider === "test" ? "Original test draft" : "Original AI draft"}
        </span>
      }
      description={
        o.provider === "test"
          ? `Test draft — not written by Gemini. Added ${formatDateTime(o.generated_at)} from a template. Never modified.`
          : `Generated ${formatDateTime(o.generated_at)} by ${o.model_name} · ${o.prompt_version}. Never modified.`
      }
    >
      <div className="space-y-4">
        <div className="rounded-2xl bg-slate-50 p-4">
          <p className="text-[12px] font-medium text-slate-500">Subject</p>
          <p className="mb-3 text-[15px] font-semibold text-slate-900">{o.subject}</p>
          <p className="text-[14px] leading-relaxed whitespace-pre-wrap text-slate-800">{o.body}</p>
        </div>
        {cited.length > 0 && (
          <div className="space-y-2">
            <p className="text-[13px] font-semibold text-slate-900">Evidence the AI cited</p>
            <ul className="space-y-1.5">
              {cited.map((c) => (
                <li key={c.label} className="text-[12.5px] leading-relaxed text-slate-600">
                  <span className="mr-1.5 rounded-md bg-black/[0.05] px-1.5 py-0.5 font-mono text-[11px] text-slate-700">
                    {c.label}
                  </span>
                  “{c.excerpt}”{" "}
                  <a
                    href={c.source_url}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="inline-flex items-center gap-0.5 text-indigo-700 hover:underline"
                  >
                    source <ExternalLink className="size-3" />
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )}
        {draft.generation_details.personalization_basis && (
          <p className="text-[12.5px] text-slate-500">
            <span className="font-medium text-slate-700">Why it’s specific: </span>
            {draft.generation_details.personalization_basis}
          </p>
        )}
      </div>
    </SectionCard>
  );
}

// ---------------------------------------------------------------------------- editor

function EditorCard({
  draft,
  onSaved,
  onReload,
}: {
  draft: DraftDetail;
  onSaved: (d: DraftDetail) => void;
  onReload: () => void;
}) {
  const [subject, setSubject] = useState(draft.current.subject);
  const [body, setBody] = useState(draft.current.body);
  const [saving, setSaving] = useState(false);
  const editable = draft.actions.includes("edit");
  const dirty = subject !== draft.current.subject || body !== draft.current.body;
  const approved = draft.status === "ready_to_send" || draft.status === "failed";

  async function save() {
    setSaving(true);
    try {
      const d = await api.saveVersion(draft.id, {
        subject,
        body,
        base_version_id: draft.current.version_id,
      });
      onSaved(d);
      toast.success(
        `Saved as version ${d.current.version_number} · disagreement ${d.latest_score?.score ?? "–"}/100`,
      );
    } catch (err) {
      if (err instanceof ApiError && err.code === "stale_version") {
        toast.error(err.message);
        onReload();
      } else toast.error(errorText(err, "Could not save the changes."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <SectionCard
      title={
        <span className="flex items-center gap-2">
          <PenLine className="size-4 text-indigo-600" /> Your version
        </span>
      }
      description={
        draft.current.version_number === 0
          ? undefined
          : `Editing version ${draft.current.version_number}`
      }
    >
      <div className="space-y-3">
        <label className="block space-y-1.5">
          <span className="text-[12px] font-medium text-slate-500">Subject</span>
          <Input
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            disabled={!editable || saving}
            maxLength={300}
            className={cn(FIELD, "h-11 font-semibold")}
          />
        </label>
        <label className="block space-y-1.5">
          <span className="text-[12px] font-medium text-slate-500">Body</span>
          <Textarea
            value={body}
            onChange={(e) => setBody(e.target.value)}
            disabled={!editable || saving}
            className={cn(FIELD, "min-h-72 py-3 leading-relaxed")}
          />
        </label>
        {approved && editable && dirty && (
          <p className="text-[12.5px] text-amber-800">
            Saving withdraws the current approval; you’ll approve the new version again.
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button
            onClick={save}
            disabled={!editable || !dirty || saving || !subject.trim() || !body.trim()}
          >
            {saving && <LoaderCircle className="animate-spin" />} Save Changes
          </Button>
          {dirty && !saving && (
            <Button
              variant="ghost"
              onClick={() => {
                setSubject(draft.current.subject);
                setBody(draft.current.body);
              }}
            >
              Discard
            </Button>
          )}
          {!editable && (
            <span className="text-[12.5px] text-slate-500">
              {draft.status === "sent"
                ? "Sent emails can’t be edited."
                : "Reopen the draft to edit it."}
            </span>
          )}
        </div>
      </div>
    </SectionCard>
  );
}

// ---------------------------------------------------------------------------- decision

function DecisionCard({
  draft,
  onChanged,
  onReload,
}: {
  draft: DraftDetail;
  onChanged: (d: DraftDetail) => void;
  onReload: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [mode, setMode] = useState<"idle" | "confirm-send" | "reject">("idle");
  const [reason, setReason] = useState("");
  const can = (a: string) => draft.actions.includes(a as never);
  const version = draft.current.version_number;
  const sendingVersion = draft.approved_version_number;
  const lastFailed = draft.sends.at(-1)?.status === "failed" ? draft.sends.at(-1) : null;

  async function run(label: string, fn: () => Promise<DraftDetail>, ok: string) {
    setBusy(label);
    try {
      onChanged(await fn());
      setMode("idle");
      toast.success(ok);
    } catch (err) {
      toast.error(errorText(err, "The action failed."));
      if (
        err instanceof ApiError &&
        (err.code === "stale_version" || err.code === "invalid_transition")
      )
        onReload();
    } finally {
      setBusy(null);
    }
  }

  const sent = draft.sends.find((s) => s.status === "sent");
  return (
    <SectionCard
      title={
        <span className="flex items-center gap-2">
          <ShieldCheck className="size-4 text-emerald-600" /> Your decision
        </span>
      }
      description="Nothing is sent until you approve and confirm."
    >
      <div className="space-y-4 text-[14px]">
        {sent ? (
          <div className="rounded-2xl bg-emerald-500/[0.08] px-4 py-3 text-emerald-900">
            Sent to <b className="font-semibold">{sent.to_email}</b> on{" "}
            {formatDateTime(sent.attempted_at)} by {sent.sent_by}
            {sent.version_id ? ` (version ${sendingVersion})` : " (original AI draft)"}.
          </div>
        ) : draft.status === "rejected" ? (
          <p className="text-slate-600">
            This draft was rejected. Reopen it to keep working on it.
          </p>
        ) : draft.status === "ready_to_send" || draft.status === "failed" ? (
          <p className="text-slate-700">
            Approved by {draft.approved_by}{" "}
            {draft.approved_at ? `on ${formatDateTime(draft.approved_at)}` : ""}:{" "}
            <b className="font-semibold">
              {sendingVersion === 0 ? "the original AI draft" : `version ${sendingVersion}`}
            </b>
            .
          </p>
        ) : (
          <p className="text-slate-700">
            Approve{" "}
            <b className="font-semibold">
              {version === 0 ? "the original AI draft" : `version ${version}`}
            </b>{" "}
            to mark it ready to send.
          </p>
        )}

        {lastFailed && draft.status === "failed" && (
          <p className="flex items-start gap-2 rounded-2xl bg-rose-500/[0.08] px-3 py-2 text-[13px] text-rose-800">
            <CircleAlert className="mt-0.5 size-4 shrink-0" /> Last attempt failed:{" "}
            {lastFailed.error}
          </p>
        )}

        {can("send") && !draft.sending.configured && (
          <p className="rounded-2xl bg-amber-500/[0.08] px-3 py-2 text-[13px] text-amber-900">
            {draft.sending.reason}
          </p>
        )}
        {can("send") && !draft.recipient.email && (
          <p className="rounded-2xl bg-amber-500/[0.08] px-3 py-2 text-[13px] text-amber-900">
            There is no email address for this contact, so it can’t be sent.
          </p>
        )}

        {mode === "confirm-send" ? (
          <div className="space-y-3 rounded-2xl bg-slate-50 p-4">
            <p className="font-medium text-slate-900">
              Send {sendingVersion === 0 ? "the original AI draft" : `version ${sendingVersion}`} to{" "}
              {draft.recipient.email}
              {draft.sending.from_email ? ` from ${draft.sending.from_email}` : ""}?
            </p>
            <p className="text-[13px] text-slate-500">
              This delivers a real email and can’t be undone.
            </p>
            <div className="flex gap-2">
              <Button
                onClick={() =>
                  run(
                    "send",
                    () => api.sendDraft(draft.id, draft.approved_version_id),
                    "Email sent.",
                  )
                }
                disabled={busy !== null}
              >
                {busy === "send" ? <LoaderCircle className="animate-spin" /> : <Send />} Send now
              </Button>
              <Button variant="ghost" onClick={() => setMode("idle")} disabled={busy !== null}>
                Cancel
              </Button>
            </div>
          </div>
        ) : mode === "reject" ? (
          <div className="space-y-3 rounded-2xl bg-slate-50 p-4">
            <label className="block space-y-1.5">
              <span className="text-[12px] font-medium text-slate-500">Why reject it?</span>
              <Textarea
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                className={cn(FIELD, "min-h-20 bg-white")}
                placeholder="e.g. Wrong angle for this company"
              />
            </label>
            <div className="flex gap-2">
              <Button
                variant="destructive"
                disabled={!reason.trim() || busy !== null}
                onClick={() =>
                  run("reject", () => api.rejectDraft(draft.id, reason.trim()), "Draft rejected.")
                }
              >
                {busy === "reject" && <LoaderCircle className="animate-spin" />} Reject draft
              </Button>
              <Button variant="ghost" onClick={() => setMode("idle")}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            {can("approve") && (
              <Button
                onClick={() =>
                  run(
                    "approve",
                    () => api.approveDraft(draft.id, draft.current.version_id),
                    "Marked ready to send.",
                  )
                }
                disabled={busy !== null}
              >
                {busy === "approve" ? <LoaderCircle className="animate-spin" /> : <ThumbsUp />} Mark
                ready to send
              </Button>
            )}
            {can("send") && (
              <Button
                onClick={() => setMode("confirm-send")}
                disabled={!draft.sending.configured || !draft.recipient.email || busy !== null}
              >
                <Send /> {draft.status === "failed" ? "Retry send…" : "Send…"}
              </Button>
            )}
            {can("reopen") && (
              <Button
                variant="outline"
                onClick={() => run("reopen", () => api.reopenDraft(draft.id), "Draft reopened.")}
                disabled={busy !== null}
              >
                <RotateCcw /> Reopen
              </Button>
            )}
            {can("reject") && (
              <Button variant="outline" onClick={() => setMode("reject")} disabled={busy !== null}>
                <X /> Reject
              </Button>
            )}
          </div>
        )}
      </div>
    </SectionCard>
  );
}

// ---------------------------------------------------------------------------- comparison + score

function ComparisonSection({ draft }: { draft: DraftDetail }) {
  const versions = draft.versions;
  const [picked, setPicked] = useState<string | null>(null);
  const selected = versions.find((v) => v.id === picked) ?? versions.at(-1) ?? null;
  const cmp = useApi(selected ? `compare:${draft.id}:${selected.id}` : null, (s) =>
    api.compareDraft(draft.id, selected?.id ?? null, s),
  );

  if (!selected)
    return (
      <SectionCard
        title="Original vs. your version"
        description="Appears after you save your first change."
      >
        <div className="space-y-3">
          <EmptyState title="No edits yet">
            Edit the subject or body and press Save Changes.
          </EmptyState>
          <InterventionNote />
        </div>
      </SectionCard>
    );

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
      <SectionCard
        className="min-w-0"
        title="Original vs. your version"
        description="Added, removed and replaced text, sentence by sentence."
        action={
          versions.length > 1 ? (
            <Segmented
              label="Version"
              value={selected.id}
              onChange={setPicked}
              options={versions.map((v) => ({ value: v.id, label: `v${v.version_number}` }))}
            />
          ) : undefined
        }
      >
        {cmp.status === "loading" && <LoadingState label="Comparing…" />}
        {cmp.status === "error" && <ErrorState error={cmp.error} onRetry={cmp.reload} />}
        {cmp.status === "success" && <DiffView comparison={cmp.data} />}
      </SectionCard>
      <SectionCard
        className="min-w-0"
        title="Disagreement analysis"
        description={`Version ${selected.version_number} against the original AI draft.`}
      >
        {selected.score ? (
          <DisagreementPanel score={selected.score} />
        ) : (
          <p className="text-[14px] text-slate-500">No score stored for this version.</p>
        )}
      </SectionCard>
    </div>
  );
}

// ---------------------------------------------------------------------------- history

function HistoryCard({ draft }: { draft: DraftDetail }) {
  const versionNo = new Map(draft.versions.map((v) => [v.id, v.version_number]));
  return (
    <SectionCard
      title={
        <span className="flex items-center gap-2">
          <History className="size-4 text-slate-500" /> History
        </span>
      }
    >
      <ol className="relative space-y-4 border-l border-black/[0.08] pl-5">
        {draft.events.map((e) => {
          const vn = e.version_id ? versionNo.get(e.version_id) : null;
          return (
            <li key={e.id} className="relative">
              <span
                className={cn(
                  "absolute top-1.5 -left-[25px] size-2.5 rounded-full ring-4 ring-white",
                  e.event_type === "sent"
                    ? "bg-emerald-500"
                    : e.event_type === "send_failed" || e.event_type === "rejected"
                      ? "bg-rose-500"
                      : e.event_type === "approved"
                        ? "bg-indigo-600"
                        : "bg-slate-300",
                )}
              />
              <p className="text-[14px] font-medium text-slate-900">
                {OUTREACH_EVENT_LABEL[e.event_type]}
                {vn ? ` · version ${vn}` : e.event_type === "approved" ? " · original" : ""}
                {e.event_type === "scored" &&
                  ` · ${e.details.score}/100 (${e.details.methodology_version})`}
              </p>
              <p className="text-[12.5px] text-slate-500">
                {e.actor} · {formatDateTime(e.created_at)}
                {e.to_status && ` · → ${OUTREACH_STATUS_META[e.to_status].label}`}
              </p>
              {e.comment && <p className="mt-1 text-[13px] text-slate-700">“{e.comment}”</p>}
              {e.event_type === "send_failed" && e.details.error && (
                <p className="mt-1 text-[13px] text-rose-700">{e.details.error}</p>
              )}
            </li>
          );
        })}
      </ol>
    </SectionCard>
  );
}
