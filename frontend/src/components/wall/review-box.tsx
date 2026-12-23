"use client";

import { useState } from "react";
import { Check, CircleCheck, LoaderCircle, PenLine, Pencil, Send } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import type { PipelineRun, RunTop } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { DemoOnly, Waiting } from "./bits";
import { Box } from "./box-title";
import { CountUp } from "./count-up";

const isOpen = (t: RunTop) => t.draft_status !== "sent" && t.draft_status !== "rejected";

/** The emails still to check. The line at the top of the page uses this too, so both always agree. */
export const toReview = (run: PipelineRun | null | undefined) =>
  (run?.top ?? []).filter((t) => t.draft_id && isOpen(t));

/** Check it, change it, send it: the same steps and the same rules as the Home page. */
export function ReviewBox({
  run,
  sent,
  onChange,
}: {
  run: PipelineRun | null | undefined;
  /** Every email sent so far: the same number as on the line at the top. */
  sent: number | undefined;
  onChange: () => Promise<void>;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const emails = (run?.top ?? []).filter((t) => t.draft_id);
  const left = toReview(run).length;
  const shown = emails.find((t) => t.draft_id === picked) ?? emails.find(isOpen) ?? emails[0];
  return (
    <Box
      title="Review and send"
      icon={PenLine}
      glyph="glyph-pink"
      tint="#e0337f"
      tall
      face={
        <>
          <dl className="grid w-full grid-cols-2 divide-x divide-slate-200">
            <Count label="To review" value={run === undefined ? undefined : left} />
            <Count label="Sent" value={sent} className="text-emerald-700!" />
          </dl>
          {left > 0 && (
            <span className="wall-send mt-4 flex h-10 items-center gap-2 rounded-full px-5 text-[16px] font-semibold text-white">
              <Send aria-hidden className="size-4" /> Review
            </span>
          )}
        </>
      }
    >
      {!shown ? (
        <Waiting icon={PenLine}>Emails to check appear here</Waiting>
      ) : (
        <>
          <div className="mb-3 flex shrink-0 gap-1.5">
            {emails.map((t) => (
              <button
                key={t.draft_id}
                type="button"
                aria-pressed={t === shown}
                onClick={() => setPicked(t.draft_id)}
                className={cn(
                  "flex min-h-8 min-w-0 flex-1 items-center justify-center gap-1 rounded-full px-2 text-[13px] font-semibold transition-colors",
                  t === shown
                    ? "bg-slate-900 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200",
                )}
              >
                {t.draft_status === "sent" && (
                  <Check
                    aria-label="Sent:"
                    className="size-3.5 shrink-0 text-emerald-500"
                    strokeWidth={3}
                  />
                )}
                <span className="truncate">{t.name}</span>
              </button>
            ))}
          </div>
          <Email
            key={shown.draft_id}
            t={shown}
            canSend={!!run?.company_email_set}
            onChange={onChange}
            onBusy={() => setPicked(shown.draft_id)}
          />
        </>
      )}
    </Box>
  );
}

function Count({
  label,
  value,
  className,
}: {
  label: string;
  value: number | undefined;
  className?: string;
}) {
  return (
    <div className="flex flex-col-reverse items-center">
      <dt className="mt-2 text-[17px] font-semibold text-slate-900">{label}</dt>
      <dd className={cn("wall-big", className)}>
        <CountUp value={value} />
      </dd>
    </div>
  );
}

function Email({
  t,
  canSend,
  onChange,
  onBusy,
}: {
  t: RunTop;
  canSend: boolean;
  onChange: () => Promise<void>;
  /** Keeps this email on screen, so sending it does not jump to the next one. */
  onBusy: () => void;
}) {
  const [edit, setEdit] = useState<{ subject: string; body: string; base: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const id = t.draft_id!;
  const same = edit?.subject.trim() === t.subject && edit?.body.trim() === t.body;

  async function act(request: () => Promise<unknown>) {
    setBusy(true);
    onBusy();
    try {
      await request();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Something went wrong. Try again.");
    } finally {
      await onChange();
      setSure(false);
      setBusy(false);
    }
  }

  const save = () =>
    act(async () => {
      if (!edit) return;
      await api.draftEdit(id, { subject: edit.subject, body: edit.body, base_version: edit.base });
      setEdit(null);
    });
  const send = () =>
    act(async () => {
      await api.sendFinal(id);
      // As on the Home page: the agent studies what was changed. If it fails, the next email covers it.
      void api.learnStyle().catch(() => undefined);
    });

  if (edit)
    return (
      <form
        className="flex min-h-0 flex-1 flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <Input
          aria-label="Subject"
          value={edit.subject}
          maxLength={200}
          required
          disabled={busy}
          onChange={(e) => setEdit({ ...edit, subject: e.target.value })}
        />
        <Textarea
          aria-label="Email"
          value={edit.body}
          maxLength={8000}
          required
          disabled={busy}
          onChange={(e) => setEdit({ ...edit, body: e.target.value })}
          className="field-sizing-fixed min-h-40 flex-1 resize-none text-[14.5px] leading-relaxed"
        />
        <div className="flex gap-2">
          <Button
            type="submit"
            className="flex-1"
            disabled={busy || same || !edit.subject.trim() || !edit.body.trim()}
          >
            {busy ? <LoaderCircle className="animate-spin" /> : <Check />} Save
          </Button>
          <Button type="button" variant="outline" disabled={busy} onClick={() => setEdit(null)}>
            Cancel
          </Button>
        </div>
      </form>
    );

  return (
    <>
      <article className="flex min-h-40 flex-1 flex-col overflow-hidden rounded-[18px] bg-slate-50">
        <p className="flex shrink-0 items-center gap-2 border-b border-slate-200 px-4 py-2 text-[13.5px] text-slate-600">
          To <b className="truncate font-semibold text-slate-900">{t.contact_name ?? t.name}</b>
          <DemoOnly />
        </p>
        <div tabIndex={0} className="wall-scroll flex-1 px-4 py-3">
          <h3 className="text-[16px] font-semibold text-slate-900">{t.subject}</h3>
          <p className="mt-1.5 text-[14.5px] leading-relaxed whitespace-pre-wrap text-slate-800">
            {t.body}
          </p>
        </div>
      </article>
      {t.draft_status === "sent" ? (
        <p className="wall-pop mt-3 flex h-11 shrink-0 items-center justify-center gap-2 rounded-full bg-emerald-50 text-[16px] font-semibold text-emerald-800">
          <CircleCheck aria-hidden className="size-5" /> Sent
        </p>
      ) : t.draft_status === "rejected" ? (
        <p className="wall-note mt-3 text-center">Rejected</p>
      ) : (
        <div className="mt-3 flex shrink-0 gap-2">
          <Button
            variant="outline"
            className="h-11"
            disabled={busy}
            onClick={() => {
              onBusy();
              setEdit({ subject: t.subject ?? "", body: t.body ?? "", base: t.version });
            }}
          >
            <Pencil /> Edit
          </Button>
          <button
            type="button"
            disabled={!canSend || busy}
            onClick={() => (sure ? void send() : setSure(true))}
            onBlur={() => setSure(false)}
            className="wall-send flex h-11 min-w-0 flex-1 items-center justify-center gap-2 rounded-full px-4 text-[16px] font-semibold text-white disabled:opacity-60"
          >
            {busy ? (
              <LoaderCircle aria-hidden className="size-5 animate-spin" />
            ) : (
              <Send aria-hidden className="size-5 shrink-0" />
            )}
            <span className="truncate">
              {busy ? "Sending…" : !canSend ? "Sending is off" : sure ? "Yes, send it" : "Send"}
            </span>
          </button>
        </div>
      )}
    </>
  );
}
