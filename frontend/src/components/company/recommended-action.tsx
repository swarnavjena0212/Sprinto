"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Ban, Mail, SearchCheck, UserRound, Users } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { StatusBadge } from "@/components/shared/status-badge";
import { ACTION_META } from "@/lib/labels";
import type { Company, RecommendedAction as Action } from "@/lib/types";
import { cn } from "@/lib/utils";

const ACTIONS: { id: Action; icon: LucideIcon; explain: string }[] = [
  {
    id: "contact",
    icon: Mail,
    explain: "Move to outreach. A draft is prepared for your review — nothing is sent.",
  },
  {
    id: "research_further",
    icon: SearchCheck,
    explain: "Collect more evidence before deciding.",
  },
  {
    id: "human_review",
    icon: Users,
    explain: "Park for a closer look by you or the team.",
  },
  {
    id: "reject",
    icon: Ban,
    explain: "Not a fit. Kept with its reason so the decision can be defended.",
  },
];

export function RecommendedAction({ company }: { company: Company }) {
  const [decision, setDecision] = useState<Action | null>(null);
  const recommended = ACTION_META[company.recommendedAction];

  function choose(action: Action) {
    setDecision(action);
    toast.success(`Decision recorded: ${ACTION_META[action].label}`, {
      description:
        "Demo mode — stored in this page only and lost on reload. Nothing was sent or saved.",
    });
  }

  return (
    <div className="space-y-4">
      <div className="rounded-lg bg-slate-50 p-3.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">Recommended</span>
          <StatusBadge label={recommended.label} tone={recommended.tone} />
        </div>
        <p className="mt-2 text-sm text-slate-700">{company.actionRationale}</p>
      </div>

      <div>
        <p className="mb-2 text-xs font-medium text-muted-foreground">Your decision</p>
        <div className="grid gap-2">
          {ACTIONS.map((a) => {
            const Icon = a.icon;
            const selected = decision === a.id;
            const isRecommended = company.recommendedAction === a.id;
            return (
              <button
                key={a.id}
                type="button"
                onClick={() => choose(a.id)}
                aria-pressed={selected}
                className={cn(
                  "flex items-start gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors",
                  selected
                    ? "border-indigo-400 bg-indigo-50/70 ring-2 ring-indigo-100"
                    : "hover:border-slate-300 hover:bg-slate-50",
                )}
              >
                <Icon
                  className={cn(
                    "mt-0.5 size-4 shrink-0",
                    selected ? "text-indigo-600" : "text-slate-500",
                  )}
                />
                <span className="min-w-0">
                  <span className="flex items-center gap-2 text-sm font-medium">
                    {ACTION_META[a.id].label}
                    {isRecommended && (
                      <span className="text-[11px] font-semibold tracking-wide text-indigo-600 uppercase">
                        Recommended
                      </span>
                    )}
                  </span>
                  <span className="block text-xs text-muted-foreground">{a.explain}</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export function SuggestedContactCard({ company }: { company: Company }) {
  const c = company.contact;
  if (!c) {
    return (
      <p className="text-sm text-muted-foreground">
        No contact identified yet. Contact discovery runs after qualification (roadmap phase 6).
      </p>
    );
  }
  return (
    <div className="flex items-start gap-3">
      <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-slate-100">
        <UserRound className="size-4 text-slate-600" />
      </span>
      <div className="min-w-0 space-y-0.5">
        <p className="text-sm font-medium">{c.name}</p>
        <p className="text-sm text-muted-foreground">{c.title}</p>
        <p className="font-mono text-xs break-all text-slate-700">{c.email ?? "Email not found"}</p>
        <p className="pt-1 text-xs text-muted-foreground">
          Matched POC level: <span className="font-medium text-slate-700">{c.pocLevel}</span>
        </p>
      </div>
    </div>
  );
}
