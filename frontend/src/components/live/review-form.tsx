"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/client";
import { api } from "@/lib/api/endpoints";
import type { DecisionCreate } from "@/lib/api/types";

const REVIEWER_KEY = "sprinto.reviewer";

export type ReviewAction = {
  label: string;
  variant?: "default" | "outline" | "destructive";
  /** Builds the decision; return a string to block submission with that message. */
  build: (comments: string) => Omit<DecisionCreate, "reviewer" | "comments"> | string;
};

/**
 * Records a reviewer decision in the append-only audit trail. It never edits the AI result:
 * the backend stores the decision as a new row that refers to the assessment or signal.
 */
export function ReviewForm({
  companyId,
  actions,
  onRecorded,
  note,
  formId,
}: {
  companyId: string;
  /** Distinguishes input ids when several forms appear for one company. */
  formId?: string;
  actions: ReviewAction[];
  onRecorded: () => void;
  note?: string;
}) {
  const [reviewer, setReviewer] = useState(() =>
    typeof window === "undefined" ? "" : (localStorage.getItem(REVIEWER_KEY) ?? ""),
  );
  const [comments, setComments] = useState("");
  const fid = formId ?? companyId;
  const [busy, setBusy] = useState<string | null>(null);

  async function submit(action: ReviewAction) {
    if (!reviewer.trim()) {
      toast.error("Enter your name so the audit trail shows who decided.");
      return;
    }
    const built = action.build(comments.trim());
    if (typeof built === "string") {
      toast.error(built);
      return;
    }
    setBusy(action.label);
    try {
      localStorage.setItem(REVIEWER_KEY, reviewer.trim());
      await api.recordDecision(companyId, {
        ...built,
        reviewer: reviewer.trim(),
        comments: comments.trim() || undefined,
      });
      toast.success(`${action.label} recorded in the audit trail.`);
      setComments("");
      onRecorded();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not record the decision.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-3 rounded-2xl bg-indigo-500/[0.08] p-3">
      {note && <p className="text-xs font-medium text-slate-600">{note}</p>}
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-1">
          <Label htmlFor={`reviewer-${fid}`}>Reviewer</Label>
          <Input
            id={`reviewer-${fid}`}
            value={reviewer}
            onChange={(e) => setReviewer(e.target.value)}
            placeholder="Your name"
            maxLength={120}
            className="bg-white"
          />
        </div>
        <div className="space-y-1 sm:col-span-2">
          <Label htmlFor={`comments-${fid}`}>Comments</Label>
          <Textarea
            id={`comments-${fid}`}
            value={comments}
            onChange={(e) => setComments(e.target.value)}
            placeholder="Why? (required when overriding)"
            rows={2}
            maxLength={5000}
            className="min-h-0 bg-white"
          />
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {actions.map((a) => (
          <Button
            key={a.label}
            size="sm"
            variant={a.variant ?? "outline"}
            disabled={busy !== null}
            onClick={() => submit(a)}
          >
            {busy === a.label ? "Saving…" : a.label}
          </Button>
        ))}
      </div>
    </div>
  );
}
