"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { ArrowUpRight, FlaskConical, LoaderCircle, Send, Sparkles, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import { EXECUTION_META, OUTREACH_STATUS_META } from "@/lib/api/labels";
import type {
  DraftDetail,
  EmailQualityScore,
  OutreachConfig,
  OutreachEligible,
  QualityComparison,
} from "@/lib/api/types";
import { useApi } from "@/lib/api/use-api";
import { usePolling } from "@/lib/api/use-polling";
import { formatDateTime } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { ComparisonPanel, RoundsChart } from "./score-rounds";

const CARD = "rounded-[24px] bg-white p-5 shadow-[var(--shadow-card)] sm:p-6";
const FIELD =
  "w-full rounded-2xl bg-black/[0.04] px-3.5 py-2.5 text-[15px] text-slate-900 outline-none transition placeholder:text-slate-400 focus:bg-white focus:ring-4 focus:ring-indigo-600/20 disabled:opacity-70";

/**
 * "Email a company": Gemini drafts, you read and edit, then send — only to your own test
 * addresses. After sending, the email gets a quality score; your edits and rejections are
 * given to Gemini as style guidance for the next draft.
 */
export function ComposeSection({
  eligible,
  config,
  onChanged,
}: {
  eligible: OutreachEligible[];
  config: OutreachConfig;
  onChanged: () => void;
}) {
  const [companyId, setCompanyId] = useState<string>(
    () => (eligible.find((e) => e.latest_draft_id) ?? eligible[0])?.company_id ?? "",
  );
  const [instructions, setInstructions] = useState("");
  const [runNonce, setRunNonce] = useState(0);
  const [draftsNonce, setDraftsNonce] = useState(0);
  const [starting, setStarting] = useState(false);

  const company = eligible.find((e) => e.company_id === companyId);
  const drafts = useApi(companyId ? `compose-drafts:${companyId}:${draftsNonce}` : null, (s) =>
    api.companyDrafts(companyId, s),
  );
  const latestId = useMemo(() => {
    const items = drafts.data?.items ?? [];
    return [...items].sort((a, b) => b.created_at.localeCompare(a.created_at))[0]?.id ?? null;
  }, [drafts.data]);

  const run = usePolling(
    `compose-run:${companyId}:${runNonce}`,
    (s) =>
      runNonce === 0
        ? Promise.resolve(company?.drafting ?? null)
        : api.getDraftingRun(companyId, s),
    (r) => {
      const active = Boolean(r && EXECUTION_META[r.status].active);
      if (!active && runNonce > 0) {
        setDraftsNonce((n) => n + 1);
        onChanged();
      }
      return active;
    },
  );
  const writing = Boolean(run.data && EXECUTION_META[run.data.status].active);
  const runFailed = run.data?.status === "failed" ? run.data.error_details : null;

  async function draftAnother() {
    if (!companyId) return;
    setStarting(true);
    try {
      await api.generateDraft(companyId, instructions);
      setRunNonce((n) => n + 1);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not start drafting.");
    } finally {
      setStarting(false);
    }
  }

  if (eligible.length === 0) {
    return (
      <div className={cn(CARD, "text-[14px] text-slate-500")}>
        No company is ready for an email yet. Qualify a company, then approve or select its
        decision-maker on the company page.
      </div>
    );
  }

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      <div className={cn(CARD, "space-y-4")}>
        <label className="block">
          <span className="mb-1.5 block text-[13px] font-medium text-slate-600">Company</span>
          <select
            value={companyId}
            onChange={(e) => {
              setCompanyId(e.target.value);
              setRunNonce(0);
            }}
            className={cn(FIELD, "appearance-none bg-[length:16px] pr-9")}
          >
            {eligible.map((e) => (
              <option key={e.company_id} value={e.company_id}>
                {e.company_name} — {e.contact_name}
                {e.contact_title ? `, ${e.contact_title}` : ""}
                {e.is_test ? " · test draft" : ""}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="mb-1.5 block text-[13px] font-medium text-slate-600">
            Anything Gemini should do differently?{" "}
            <span className="text-slate-400">(optional)</span>
          </span>
          <input
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            maxLength={500}
            placeholder="Shorter and friendlier"
            className={FIELD}
          />
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <Button
            onClick={draftAnother}
            disabled={!config.ai_configured || starting || writing || company?.is_test}
            title={config.ai_configured ? undefined : "Add a Gemini API key in the backend settings"}
          >
            {starting || writing ? <LoaderCircle className="animate-spin" /> : <Sparkles />}
            {writing ? "Gemini is writing…" : latestId ? "Draft another" : "Draft an email"}
          </Button>
          {company?.is_test && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-violet-500/[0.1] px-2.5 py-1 text-[12.5px] font-medium text-violet-700">
              <FlaskConical className="size-3.5" /> Test draft — not written by Gemini
            </span>
          )}
          {!config.ai_configured && (
            <span className="text-[12.5px] text-amber-700">
              Needs a Gemini API key in the backend settings.
            </span>
          )}
        </div>
        {runFailed && (
          <p className="rounded-2xl bg-rose-500/[0.07] px-3 py-2 text-[13px] text-rose-800">
            Last draft failed: {runFailed}
          </p>
        )}

        {latestId ? (
          <DraftEditor
            key={latestId}
            id={latestId}
            config={config}
            onChanged={() => {
              setDraftsNonce((n) => n + 1);
              onChanged();
            }}
          />
        ) : drafts.status === "success" ? (
          <p className="text-[14px] text-slate-500">
            No email for {company?.company_name} yet. Draft one above.
          </p>
        ) : null}
      </div>

      {latestId ? <ScoreCardLoader key={latestId} id={latestId} /> : <ScoreCard draft={null} />}
    </div>
  );
}

// ---------------------------------------------------------------------------- the draft itself

function needsScorePolling(d: DraftDetail): boolean {
  const lastSent = d.sends.find((s) => s.status === "sent");
  return Boolean(lastSent && !d.quality_scores.some((q) => q.send_id === lastSent.id));
}

function DraftEditor({
  id,
  config,
  onChanged,
}: {
  id: string;
  config: OutreachConfig;
  onChanged: () => void;
}) {
  const [nonce, setNonce] = useState(0);
  const draft = usePolling(
    `compose-draft:${id}:${nonce}`,
    (s) => api.getDraft(id, s),
    needsScorePolling,
  );
  const d = draft.data;
  if (draft.error && !d) {
    return <p className="text-[13px] text-rose-700">{draft.error.message}</p>;
  }
  if (!d) {
    return (
      <p className="flex items-center gap-2 text-[13px] text-slate-500">
        <LoaderCircle className="size-4 animate-spin" /> Loading the latest draft…
      </p>
    );
  }
  // Keyed by the stored text: the fields reset when a new version is saved or the status
  // changes, but not on every poll.
  return (
    <DraftForm
      key={`${d.current.version_id ?? "orig"}:${d.status}`}
      d={d}
      config={config}
      onChanged={onChanged}
      reload={() => setNonce((n) => n + 1)}
    />
  );
}

function DraftForm({
  d,
  config,
  onChanged,
  reload,
}: {
  d: DraftDetail;
  config: OutreachConfig;
  onChanged: () => void;
  reload: () => void;
}) {
  const [subject, setSubject] = useState(d.current.subject);
  const [body, setBody] = useState(d.current.body);
  const [to, setTo] = useState(config.sending.test_recipients[0] ?? "");
  const [busy, setBusy] = useState<"send" | "reject" | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");

  const roundsLeft = d.review_rounds.max - d.review_rounds.used;
  const sentToCompany = d.sends.some((s) => s.status === "sent" && !s.is_test);
  // A test send finishes one review round; the draft stays editable until the rounds run out.
  const closed =
    d.status === "rejected" || (d.status === "sent" && (roundsLeft <= 0 || sentToCompany));
  const used = d.generation_details.past_decisions_used ?? [];
  const lastSend = d.sends[d.sends.length - 1];
  const changed = subject.trim() !== d.current.subject || body.trim() !== d.current.body;
  const sendable =
    !closed && config.sending.configured && Boolean(to) && subject.trim() && body.trim();

  async function sendTest() {
    setBusy("send");
    try {
      const next = await api.sendTestDraft(d.id, {
        subject,
        body,
        base_version_id: d.current.version_id,
        to,
      });
      if (next.status === "sent") toast.success(`Round ${next.review_rounds.used} sent to ${to}.`);
      else toast.error(next.sends[next.sends.length - 1]?.error ?? "The email was not sent.");
      reload();
      onChanged();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not send.");
    } finally {
      setBusy(null);
    }
  }

  async function reject() {
    if (!reason.trim()) return;
    setBusy("reject");
    try {
      await api.rejectDraft(d.id, reason.trim());
      setRejecting(false);
      setReason("");
      reload();
      onChanged();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not reject.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-4 border-t border-black/[0.05] pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[12.5px] text-slate-500">
        <span>
          {d.original.provider === "test"
            ? "A hand-written template — edit it freely, then send it to yourself."
            : used.length > 0
              ? `Gemini used ${used.length} of your past decisions to write this.`
              : "Gemini had none of your past edits or rejections to learn from yet."}
          {d.original.instructions && <> You asked: “{d.original.instructions}”.</>}
        </span>
        <span className="flex items-center gap-2">
          <span className="rounded-full bg-black/[0.05] px-2 py-0.5 font-medium text-slate-600">
            {OUTREACH_STATUS_META[d.status].label}
          </span>
          <Link
            href={`/outreach/${d.id}`}
            className="inline-flex items-center gap-0.5 font-medium text-indigo-700 hover:underline"
          >
            Compare &amp; history <ArrowUpRight className="size-3.5" />
          </Link>
        </span>
      </div>
      <p className="text-[13px] text-slate-500">
        To {d.recipient.name}
        {d.recipient.title ? `, ${d.recipient.title}` : ""} at {d.company_name}
        {d.recipient.email ? ` (${d.recipient.email})` : " (no address found)"} — sent to your test
        address instead.
      </p>
      <label className="block">
        <span className="mb-1.5 block text-[13px] font-medium text-slate-600">Subject</span>
        <input
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
          disabled={closed}
          maxLength={300}
          className={FIELD}
        />
      </label>
      <label className="block">
        <span className="mb-1.5 block text-[13px] font-medium text-slate-600">Message</span>
        <textarea
          value={body}
          onChange={(e) => setBody(e.target.value)}
          disabled={closed}
          rows={12}
          className={cn(FIELD, "resize-y leading-relaxed")}
        />
      </label>

      {d.status === "sent" && lastSend && (
        <p className="rounded-2xl bg-emerald-500/[0.08] px-3 py-2 text-[13px] text-emerald-900">
          Round {d.review_rounds.used} sent to {lastSend.to_email} on{" "}
          {formatDateTime(lastSend.attempted_at)}
          {lastSend.is_test ? " (test address)" : ""}.{" "}
          {closed
            ? roundsLeft <= 0
              ? `That was the last of ${d.review_rounds.max} review rounds.`
              : ""
            : `Edit it and send again for round ${d.review_rounds.used + 1} of ${d.review_rounds.max}.`}
        </p>
      )}
      {d.status === "sent" && closed ? null : d.status === "rejected" ? (
        <p className="rounded-2xl bg-black/[0.04] px-3 py-2 text-[13px] text-slate-600">
          Rejected: {d.events.filter((e) => e.event_type === "rejected").at(-1)?.comment}
        </p>
      ) : (
        <>
          <fieldset>
            <legend className="mb-1.5 text-[13px] font-medium text-slate-600">
              Send a test to
            </legend>
            {config.sending.test_recipients.length === 0 ? (
              <p className="text-[13px] text-amber-700">
                Add your address to the test recipients in the backend settings.
              </p>
            ) : (
              <div className="space-y-1.5">
                {config.sending.test_recipients.map((addr) => (
                  <label key={addr} className="flex items-center gap-2 text-[14px] text-slate-800">
                    <input
                      type="radio"
                      name={`to-${d.id}`}
                      value={addr}
                      checked={to === addr}
                      onChange={() => setTo(addr)}
                      className="size-4 accent-indigo-600"
                    />
                    {addr}
                  </label>
                ))}
              </div>
            )}
          </fieldset>
          {d.status === "failed" && lastSend?.error && (
            <p className="rounded-2xl bg-rose-500/[0.07] px-3 py-2 text-[13px] text-rose-800">
              Last attempt failed: {lastSend.error}
            </p>
          )}
          {!config.sending.configured && (
            <p className="text-[12.5px] text-amber-700">{config.sending.reason}</p>
          )}
          {rejecting ? (
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                autoFocus
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Why? (Gemini learns from this)"
                maxLength={2000}
                className={FIELD}
              />
              <div className="flex shrink-0 gap-2">
                <Button variant="destructive" onClick={reject} disabled={!reason.trim() || !!busy}>
                  {busy === "reject" && <LoaderCircle className="animate-spin" />}
                  Reject
                </Button>
                <Button variant="ghost" size="icon" onClick={() => setRejecting(false)}>
                  <X />
                  <span className="sr-only">Cancel</span>
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={sendTest} disabled={!sendable || !!busy}>
                {busy === "send" ? <LoaderCircle className="animate-spin" /> : <Send />}
                Send test email · round {d.review_rounds.used + 1} of {d.review_rounds.max}
              </Button>
              <Button variant="outline" onClick={() => setRejecting(true)} disabled={!!busy}>
                Reject this draft
              </Button>
              {changed && (
                <span className="text-[12.5px] text-slate-500">
                  Your edits are saved as a new version when you send.
                </span>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------- score card

function ScoreCardLoader({ id }: { id: string }) {
  const draft = usePolling(
    `compose-score:${id}`,
    (s) => api.getDraft(id, s),
    needsScorePolling,
    3000,
  );
  return <ScoreCard draft={draft.data ?? null} />;
}

function ScoreCard({ draft }: { draft: DraftDetail | null }) {
  const [picked, setPicked] = useState<number | null>(null);
  const lastSent = draft?.sends.filter((s) => s.status === "sent").at(-1);
  const rounds = draft?.quality_scores ?? [];
  const scored = rounds.filter((x) => x.status === "scored");
  const waiting = Boolean(lastSent && !rounds.some((x) => x.send_id === lastSent.id));
  const index = picked !== null && picked < rounds.length ? picked : rounds.length - 1;
  const q: EmailQualityScore | undefined = rounds[index];
  const isTest = draft?.original.provider === "test";
  const limit = draft?.review_rounds.max ?? 5;

  return (
    <div className={cn(CARD, "lg:sticky lg:top-20")}>
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-[15px] font-semibold text-slate-900">Score</p>
        {draft && (
          <span className="text-[12.5px] font-medium text-slate-500 tabular-nums">
            Review round {Math.min(draft.review_rounds.used, limit)} of {limit}
          </span>
        )}
      </div>
      {!q || !draft ? (
        waiting ? (
          <p className="mt-3 flex items-center gap-2 text-[14px] text-slate-500">
            <LoaderCircle className="size-4 animate-spin" /> Scoring the email you sent…
          </p>
        ) : (
          <p className="mt-2 text-[14px] leading-relaxed text-slate-500">
            {draft?.status === "rejected"
              ? "Rejected drafts are not scored. They count as 100 in your disagreement."
              : `Send the email to see its score out of 100. Each test send is one review round — up to ${limit}.`}
          </p>
        )
      ) : q.status === "failed" ? (
        <p className="mt-2 rounded-2xl bg-amber-500/[0.08] px-3 py-2 text-[13.5px] text-amber-900">
          Not scored. {q.error}
        </p>
      ) : (
        <>
          <p className="mt-1 flex items-baseline gap-2">
            <span className="text-[64px] leading-none font-semibold tracking-[-0.03em] text-slate-900 tabular-nums">
              {q.score}
            </span>
            <span className="text-[15px] text-slate-500">out of 100 · round {index + 1}</span>
          </p>
          <p className="mt-2 text-[13.5px] text-slate-600">
            {hasComparison(q.comparison) && q.comparison.summary.unchanged
              ? isTest
                ? "You sent it exactly as written."
                : "You sent it exactly as Gemini wrote it."
              : isTest
                ? "You edited the template before sending."
                : "You edited Gemini's draft before sending."}{" "}
            {formatDateTime(q.created_at)}
          </p>
        </>
      )}

      {draft && scored.length > 0 && (
        <div className="mt-4">
          <p className="mb-1 text-[12.5px] font-medium text-slate-500">
            Score by review round{scored.length > 1 ? " — tap a point to see that round" : ""}
          </p>
          <RoundsChart scores={rounds} max={limit} selected={index} onSelect={setPicked} />
        </div>
      )}

      {q?.status === "scored" && hasComparison(q.comparison) && (
        <ComparisonPanel
          key={q.id}
          comparison={q.comparison}
          round={index + 1}
          scoredAt={q.created_at}
          beforeLabel={isTest ? "The original test draft" : "Gemini's original draft"}
        />
      )}
    </div>
  );
}

/** Scores written before the comparison snapshot existed carry an empty object. */
function hasComparison(c: QualityComparison | Record<string, never>): c is QualityComparison {
  return "summary" in c;
}
