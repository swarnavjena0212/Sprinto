"use client";

import { useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ExternalLink,
  LoaderCircle,
  MailCheck,
  MailSearch,
  Star,
  UserRound,
  Users,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { SectionCard } from "@/components/shared/section-card";
import { StatusBadge } from "@/components/shared/status-badge";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import {
  ALIGNMENT_META,
  BASIS_LABEL,
  CONFIDENCE_META,
  CONTACT_REVIEW_META,
  CONTACT_SOURCE_LABEL,
  DISCOVERY_STATUS_LABEL,
  EMAIL_STATUS_META,
  EXECUTION_META,
  RECOMMENDATION_META,
  ROLE_GROUP_LABEL,
  ROLE_RELEVANCE_META,
  SOURCE_STATUS_META,
} from "@/lib/api/labels";
import type {
  ApiContact,
  ContactRecommendationOut,
  EmailVerificationStatus,
  SignalRun,
} from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { usePolling } from "@/lib/api/use-polling";
import { formatDate, formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { AgentRunControls } from "./agent-run";
import { EmptyState, ErrorState, LoadingState } from "./api-states";
import { EvidenceItem } from "./icp-panel";
import { ReviewForm } from "./review-form";

/**
 * Decision-maker discovery for one company: who looks relevant, why, on what evidence, and
 * whether a professional email exists and what the provider's verifier actually said.
 * Nothing here sends email — the reviewer decides who to contact.
 */
export function ContactPanel({
  companyId,
  assessed,
  onChanged,
}: {
  companyId: string;
  /** An ICP assessment exists. Whether it (or the reviewer's verdict) is Qualified is checked by the backend. */
  assessed: boolean;
  onChanged: () => void;
}) {
  const [nonce, setNonce] = useState(0);
  const run = usePolling(
    `contactrun:${companyId}:${nonce}`,
    (s) => api.getContactRun(companyId, s),
    (r) => Boolean(r && EXECUTION_META[r.status].active),
  );
  const runKey = `${run.data?.id ?? "none"}:${run.data?.status ?? ""}:${nonce}`;
  const rec = useApi(`contactrec:${companyId}:${runKey}`, (s) =>
    api.getRecommendedContact(companyId, s),
  );
  const list = useApi(`contacts:${companyId}:${runKey}`, (s) => api.getContacts(companyId, s));
  const refresh = () => {
    setNonce((n) => n + 1);
    onChanged();
  };
  const done = Boolean(run.data && ["completed", "partially_completed"].includes(run.data.status));

  return (
    <SectionCard
      className="min-w-0"
      title={
        <span className="flex items-center gap-2">
          <Users className="size-4 text-indigo-600" /> Decision-makers
        </span>
      }
      description="Likely stakeholders, not confirmed budget owners."
    >
      <div className="space-y-4">
        <AgentRunControls
          run={run.data}
          hasResult={done}
          startLabel="Find decision-makers"
          restartLabel="Re-run discovery"
          blockedReason={
            assessed
              ? null
              : "Check the fit first. Contacts are only looked up for qualified companies."
          }
          onStart={async () => {
            await api.discoverContacts(companyId);
            setNonce((n) => n + 1);
          }}
        />
        {run.error && <ErrorState error={run.error} onRetry={run.refresh} />}
        {run.data && <RunSources run={run.data} />}

        {rec.status === "loading" && <LoadingState />}
        {rec.status === "error" && <ErrorState error={rec.error} onRetry={rec.reload} />}
        {rec.status === "success" && (
          <Recommendation rec={rec.data} ran={done} companyId={companyId} onChanged={refresh} />
        )}

        {list.status === "success" && list.data.length > 0 && (
          <div className="space-y-2">
            <h3 className="text-sm font-bold text-slate-800">
              All candidates ({list.data.length})
            </h3>
            <ul className="grid gap-3 md:grid-cols-2">
              {list.data.map((c) => (
                <li key={c.id}>
                  <ContactCard contact={c} companyId={companyId} onChanged={refresh} />
                </li>
              ))}
            </ul>
          </div>
        )}

        {list.status === "success" && list.data.length > 0 && (
          <ReviewForm
            companyId={companyId}
            onRecorded={refresh}
            note="Decisions are added to the audit trail; the ranking itself is never edited. Nothing is emailed."
            actions={reviewActions(rec.status === "success" ? rec.data : null, list.data)}
          />
        )}
      </div>
    </SectionCard>
  );
}

function reviewActions(rec: ContactRecommendationOut | null, contacts: ApiContact[]) {
  const ai = rec?.ai_recommended_contact;
  return [
    {
      label: "Approve recommended",
      variant: "default" as const,
      build: () =>
        ai
          ? { decision_type: "approve_contact", contact_id: ai.contact_id }
          : "There is no recommended contact to approve.",
    },
    {
      label: "Mark discovery incomplete",
      build: (comments: string) =>
        comments
          ? { decision_type: "mark_contacts_incomplete" }
          : "Say what is missing in the comments.",
    },
  ].filter(() => contacts.length > 0);
}

// ------------------------------------------------------------------ recommended contact

function Recommendation({
  rec,
  ran,
  companyId,
  onChanged,
}: {
  rec: ContactRecommendationOut;
  ran: boolean;
  companyId: string;
  onChanged: () => void;
}) {
  const r = rec.recommended_contact;
  const status =
    DISCOVERY_STATUS_LABEL[rec.contact_discovery_status] ?? rec.contact_discovery_status;
  if (!r) {
    return (
      <EmptyState title={ran ? "No decision-maker identified" : "Not run yet"}>
        {ran
          ? (rec.summary ??
            "No publicly listed person in a relevant role was found. That does not mean the company has none.")
          : "Run discovery to read the company's public team and news pages."}
        {rec.missing_information.length > 0 && (
          <ul className="mt-2 list-disc pl-5 text-left text-xs">
            {rec.missing_information.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        )}
      </EmptyState>
    );
  }
  return (
    <div className="space-y-4 rounded-[18px] bg-slate-50 p-5 ring-1 ring-emerald-500/25">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="flex items-center gap-1.5 text-xs font-bold tracking-wide text-emerald-700 uppercase">
            <Star className="size-3.5 fill-emerald-500 text-emerald-500" />
            {rec.recommended_by === "reviewer" ? "Chosen by reviewer" : "Recommended by ranking"}
          </p>
          <p className="text-lg font-bold text-slate-900">{r.full_name}</p>
          <p className="text-sm font-medium text-slate-700">
            {r.job_title ?? "Title unknown"}
            {r.department && <span className="text-slate-500"> · {r.department}</span>}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {r.role_relevance && <StatusBadge {...ROLE_RELEVANCE_META[r.role_relevance]} />}
          {r.confidence && (
            <StatusBadge
              label={`${CONFIDENCE_META[r.confidence].label} confidence`}
              tone={CONFIDENCE_META[r.confidence].tone}
            />
          )}
          <EmailBadge status={r.email_verification_status} />
        </div>
      </div>

      {rec.recommended_by === "reviewer" &&
        rec.ai_recommended_contact &&
        rec.ai_recommended_contact.contact_id !== r.contact_id && (
          <p className="rounded-lg bg-indigo-50 px-3 py-2 text-xs text-indigo-900">
            The ranking&apos;s own pick was <strong>{rec.ai_recommended_contact.full_name}</strong>{" "}
            ({rec.ai_recommended_contact.job_title}); the reviewer chose differently.
          </p>
        )}

      <div className="grid gap-3 md:grid-cols-2">
        <div>
          <p className="text-xs font-bold text-slate-500 uppercase">Why this person</p>
          <p className="text-sm text-slate-800">{r.selection_reason}</p>
        </div>
        <div>
          <p className="text-xs font-bold text-slate-500 uppercase">Responsibilities</p>
          {r.responsibilities.length ? (
            <ul className="list-disc pl-4 text-sm text-slate-800">
              {r.responsibilities.map((x) => (
                <li key={x.statement}>{x.statement}</li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-700">
              No responsibility is stated in a public source.
              {r.responsibility_alignment && r.responsibility_basis && (
                <>
                  {" "}
                  Alignment is {ALIGNMENT_META[
                    r.responsibility_alignment
                  ].label.toLowerCase()}, {BASIS_LABEL[r.responsibility_basis]}.
                </>
              )}
            </p>
          )}
        </div>
      </div>

      {r.uncertainties.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          <p className="flex items-center gap-1 font-bold">
            <AlertTriangle className="size-3.5" /> Uncertainty
          </p>
          <ul className="list-disc pl-4">
            {r.uncertainties.map((u) => (
              <li key={u}>{u}</li>
            ))}
          </ul>
        </div>
      )}

      <ContactEvidence companyId={companyId} contactId={r.contact_id} onChanged={onChanged} open />

      <p className="text-[11px] text-slate-500">
        Discovery status: {status}
        {rec.interpretation.status &&
          ` · AI interpretation: ${rec.interpretation.status.replaceAll("_", " ")}`}
        {rec.interpretation.model && ` (${rec.interpretation.model})`}
        {rec.interpretation.note && ` — ${rec.interpretation.note}`}
      </p>
    </div>
  );
}

// ------------------------------------------------------------------ contact card

function ContactCard({
  contact: c,
  companyId,
  onChanged,
}: {
  contact: ApiContact;
  companyId: string;
  onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div
      className={cn(
        "h-full space-y-2 rounded-2xl bg-slate-50 p-3 text-sm",
        c.recommendation === "recommended" && "border-emerald-300",
        c.review_status === "rejected" && "opacity-60",
      )}
    >
      <div className="flex items-start gap-2">
        <UserRound className="mt-0.5 size-8 shrink-0 rounded-full bg-indigo-50 p-1.5 text-indigo-600" />
        <div className="min-w-0 flex-1">
          <p className="font-bold text-slate-900">
            {c.rank !== null && <span className="text-slate-400">#{c.rank} </span>}
            {c.full_name}
          </p>
          <p className="truncate text-slate-700" title={c.job_title ?? undefined}>
            {c.job_title ?? "Title unknown"}
          </p>
          <p className="text-xs text-slate-500">
            {c.department ?? "Department unknown"}
            {c.role_group && ` · ${ROLE_GROUP_LABEL[c.role_group] ?? c.role_group}`}
          </p>
        </div>
        {c.overall_score !== null && (
          <span className="rounded-lg bg-slate-100 px-2 py-1 text-xs font-bold text-slate-700">
            {c.overall_score}
          </span>
        )}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {c.recommendation && <StatusBadge {...RECOMMENDATION_META[c.recommendation]} />}
        {c.review_status && <StatusBadge {...CONTACT_REVIEW_META[c.review_status]} />}
        {c.role_relevance && <StatusBadge {...ROLE_RELEVANCE_META[c.role_relevance]} />}
        {c.contact_confidence && (
          <StatusBadge
            label={`${CONFIDENCE_META[c.contact_confidence].label} confidence`}
            tone={CONFIDENCE_META[c.contact_confidence].tone}
          />
        )}
        {c.is_outdated && <StatusBadge label="Possibly outdated" tone="warning" />}
        {!c.still_listed && <StatusBadge label="No longer listed" tone="warning" />}
        {c.conflicts.length > 0 && <StatusBadge label="Conflicting titles" tone="warning" />}
      </div>
      <EmailRow contact={c} onChanged={onChanged} />
      <div className="flex flex-wrap items-center gap-3 text-xs">
        {c.profile_url && (
          <a
            href={c.profile_url}
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-1 font-medium text-indigo-600 hover:underline"
          >
            Public profile <ExternalLink className="size-3" />
          </a>
        )}
        {c.source_url && (
          <a
            href={c.source_url}
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-1 font-medium text-indigo-600 hover:underline"
          >
            {CONTACT_SOURCE_LABEL[c.source_name ?? ""] ?? c.source_name ?? "Source"}{" "}
            <ExternalLink className="size-3" />
          </a>
        )}
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="ml-auto flex items-center gap-1 font-semibold text-slate-600 hover:text-slate-900"
        >
          Evidence & scores
          <ChevronDown className={cn("size-3.5 transition", open && "rotate-180")} />
        </button>
      </div>
      {open && (
        <>
          <ScoreBreakdown c={c} />
          {c.selection_reason && <p className="text-xs text-slate-700">{c.selection_reason}</p>}
          {[...c.conflicts, ...c.uncertainties].length > 0 && (
            <ul className="list-disc pl-4 text-xs text-amber-800">
              {[...c.conflicts, ...c.uncertainties].map((u) => (
                <li key={u}>{u}</li>
              ))}
            </ul>
          )}
          <ContactEvidence companyId={companyId} contactId={c.id} onChanged={onChanged} />
          {c.recommendation !== "recommended" && c.review_status !== "selected" && (
            <PickContact companyId={companyId} contact={c} onChanged={onChanged} />
          )}
        </>
      )}
    </div>
  );
}

function PickContact({
  companyId,
  contact,
  onChanged,
}: {
  companyId: string;
  contact: ApiContact;
  onChanged: () => void;
}) {
  return (
    <ReviewForm
      companyId={companyId}
      formId={`${companyId}-${contact.id}`}
      onRecorded={onChanged}
      note={`Choose ${contact.full_name} instead of the ranking's pick, or reject this person.`}
      actions={[
        {
          label: "Select this person",
          variant: "default",
          build: (comments) =>
            comments
              ? { decision_type: "select_contact", contact_id: contact.id }
              : "Explain why in the comments.",
        },
        {
          label: "Reject",
          variant: "destructive",
          build: () => ({ decision_type: "reject_contact", contact_id: contact.id }),
        },
      ]}
    />
  );
}

function ScoreBreakdown({ c }: { c: ApiContact }) {
  const rows: [string, number | null, string?][] = [
    ["Role relevance", c.role_relevance_score],
    [
      "Responsibility alignment",
      c.score_components.components?.responsibility_alignment ?? null,
      c.responsibility_alignment && c.responsibility_basis
        ? `${ALIGNMENT_META[c.responsibility_alignment].label}, ${BASIS_LABEL[c.responsibility_basis]}`
        : undefined,
    ],
    ["Company context", c.company_context_score],
    ["Evidence quality", c.evidence_quality_score],
  ];
  return (
    <div className="space-y-1 rounded-lg bg-slate-50 p-2 text-xs">
      {rows.map(([label, v, hint]) => (
        <div key={label} className="flex items-center gap-2">
          <span className="w-40 shrink-0 font-medium text-slate-700">{label}</span>
          <div className="h-1.5 flex-1 rounded-full bg-slate-200">
            <div
              className="h-1.5 rounded-full bg-indigo-500"
              style={{ width: `${Math.max(0, Math.min(100, v ?? 0))}%` }}
            />
          </div>
          <span className="w-8 text-right font-bold text-slate-800">{v ?? "–"}</span>
          {hint && <span className="hidden text-slate-500 lg:inline">{hint}</span>}
        </div>
      ))}
      <p className="text-[11px] text-slate-500">
        Deterministic score {c.scoring_version}
        {c.model_name ? ` · context checked by ${c.model_name}` : " · no AI model used"}
      </p>
    </div>
  );
}

// ------------------------------------------------------------------ evidence and history

function ContactEvidence({
  companyId,
  contactId,
  open = false,
}: {
  companyId: string;
  contactId: string;
  onChanged: () => void;
  open?: boolean;
}) {
  const [show, setShow] = useState(open);
  const detail = useApi(show ? `contact:${companyId}:${contactId}` : null, (s) =>
    api.getContact(companyId, contactId, s),
  );
  if (!show) {
    return (
      <button
        type="button"
        className="text-xs font-semibold text-indigo-600 hover:underline"
        onClick={() => setShow(true)}
      >
        Show evidence and history
      </button>
    );
  }
  if (detail.status === "loading") return <LoadingState />;
  if (detail.status === "error") return <ErrorState error={detail.error} onRetry={detail.reload} />;
  if (detail.status !== "success") return null;
  const d = detail.data;
  return (
    <div className="space-y-2">
      <p className="text-xs font-bold text-slate-500 uppercase">Supporting evidence</p>
      {d.evidence.length ? (
        d.evidence.map((e) => <EvidenceItem key={e.id} e={e} />)
      ) : (
        <p className="text-xs text-slate-600">No evidence linked.</p>
      )}
      {d.observations.length > 1 && (
        <details className="text-xs text-slate-700">
          <summary className="cursor-pointer font-semibold">
            Seen {d.observations.length} times — history
          </summary>
          <ul className="mt-1 space-y-0.5 pl-2">
            {d.observations.map((o) => (
              <li key={o.id}>
                {formatDate(o.observed_at)} · {o.job_title ?? "no title"} ·{" "}
                {CONTACT_SOURCE_LABEL[o.source_name] ?? o.source_name}
              </li>
            ))}
          </ul>
        </details>
      )}
      {d.enrichment_requests.length > 0 && (
        <details className="text-xs text-slate-700">
          <summary className="cursor-pointer font-semibold">
            Email provider requests ({d.enrichment_requests.length})
          </summary>
          <ul className="mt-1 space-y-0.5 pl-2">
            {d.enrichment_requests.map((q) => (
              <li key={q.id}>
                {formatDateTime(q.requested_at)} · {q.provider} {q.operation.replaceAll("_", " ")} ·{" "}
                {q.status}
                {q.http_status ? ` (HTTP ${q.http_status})` : ""}
                {q.error ? ` — ${q.error}` : ""}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ email

function EmailBadge({ status }: { status: EmailVerificationStatus }) {
  const m = EMAIL_STATUS_META[status];
  return <StatusBadge label={`Email: ${m.label}`} tone={m.tone} />;
}

function EmailRow({ contact: c, onChanged }: { contact: ApiContact; onChanged: () => void }) {
  const [busy, setBusy] = useState<"find" | "verify" | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const m = EMAIL_STATUS_META[c.email_verification_status];

  async function act(kind: "find" | "verify") {
    setBusy(kind);
    setConfigError(null);
    try {
      if (kind === "find") await api.findEmail(c.id);
      else await api.verifyEmail(c.id, c.email_verification_status !== "not_checked");
      onChanged();
    } catch (err) {
      if (err instanceof ApiError && err.code === "email_verification_not_configured")
        setConfigError(err.message);
      else toast.error(err instanceof ApiError ? err.message : "The request failed.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-1 rounded-lg bg-slate-50 px-2.5 py-2 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono font-medium text-slate-800">
          {c.email ?? "No email on record"}
        </span>
        <span title={m.hint}>
          <EmailBadge status={c.email_verification_status} />
        </span>
        {c.email_provider_status && (
          <span className="text-slate-500">provider said “{c.email_provider_status}”</span>
        )}
        <span className="ml-auto flex gap-1">
          {!c.email && (
            <Button
              size="xs"
              variant="outline"
              disabled={busy !== null}
              onClick={() => act("find")}
            >
              {busy === "find" ? <LoaderCircle className="animate-spin" /> : <MailSearch />}
              Find email
            </Button>
          )}
          {c.email && (
            <Button
              size="xs"
              variant="outline"
              disabled={busy !== null}
              onClick={() => act("verify")}
            >
              {busy === "verify" ? <LoaderCircle className="animate-spin" /> : <MailCheck />}
              {c.email_verification_status === "not_checked" ? "Verify" : "Re-verify"}
            </Button>
          )}
        </span>
      </div>
      {c.email_discovery_note && <p className="text-slate-500">{c.email_discovery_note}</p>}
      {c.email_verified_at && (
        <p className="text-slate-500">
          Checked {formatDateTime(c.email_verified_at)} via {c.email_verification_provider}
        </p>
      )}
      {configError && (
        <p role="alert" className="rounded bg-amber-50 px-2 py-1 font-medium text-amber-900">
          {configError} No address was guessed and nothing was marked verified.
        </p>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ sources

function RunSources({ run }: { run: SignalRun }) {
  if (!run.sources.length) return null;
  return (
    <details className="rounded-2xl bg-slate-50 p-3 text-xs text-slate-700">
      <summary className="cursor-pointer font-bold text-slate-800">
        Sources checked ({run.sources.filter((s) => s.status === "retrieved").length} of{" "}
        {run.sources.length} readable)
      </summary>
      <ul className="mt-2 space-y-1">
        {run.sources.map((s, i) => (
          <li key={`${s.source_name}-${i}`} className="flex flex-wrap items-center gap-2">
            <StatusBadge {...SOURCE_STATUS_META[s.status]} />
            <span className="font-semibold">
              {CONTACT_SOURCE_LABEL[s.source_name] ?? s.source_name}
            </span>
            {s.failure_reason && <span className="text-slate-500">— {s.failure_reason}</span>}
          </li>
        ))}
      </ul>
      {run.details.summary && <p className="mt-2">{run.details.summary}</p>}
    </details>
  );
}
