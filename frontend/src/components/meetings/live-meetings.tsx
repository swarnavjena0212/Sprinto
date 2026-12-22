"use client";

import { Bot, CalendarClock, History } from "lucide-react";
import { LiveHero } from "@/components/shared/live-hero";
import { SectionCard } from "@/components/shared/section-card";
import { StatTile } from "@/components/shared/stat-tile";
import { MeetingsBoard, meetingCounts, useMeetings } from "./meetings-board";

export function LiveMeetings() {
  const state = useMeetings();
  const counts = state.data ? meetingCounts(state.data.items) : null;
  const byAgent = state.data?.items.filter((m) => m.booked_by === "Reply agent").length ?? 0;
  return (
    <div className="space-y-6">
      <LiveHero
        icon={CalendarClock}
        glyph="glyph-indigo"
        section="Meetings"
        title="Who you're"
        accent="meeting"
      />

      {counts && (
        <div className="grid gap-4 sm:grid-cols-3">
          <StatTile
            label="Upcoming"
            value={counts.upcoming}
            icon={CalendarClock}
            tone="blue"
          />
          <StatTile
            label="Booked by the agent"
            value={byAgent}
            icon={Bot}
            tone="green"
          />
          <StatTile
            label="Moved"
            value={counts.moved}
            icon={History}
            tone="purple"
          />
        </div>
      )}

      <SectionCard
        title="Meetings"
      >
        <MeetingsBoard state={state} />
      </SectionCard>
    </div>
  );
}
