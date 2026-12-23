"use client";

import { Bot, CalendarClock, History } from "lucide-react";
import { Button } from "@/components/ui/button";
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
        actions={
          <Button asChild variant="outline" size="lg">
            <a
              href="https://calendar.google.com/calendar/u/1/r/week"
              target="_blank"
              rel="noreferrer"
              title="Opens your week: meetings are the blocks, gaps are free time"
            >
              <GoogleCalendarIcon /> Google Calendar
            </a>
          </Button>
        }
        icon={CalendarClock}
        glyph="glyph-indigo"
        section="Meetings"
        title="Who you're"
        accent="meeting"
      />

      {counts && (
        <div className="grid gap-4 sm:grid-cols-3">
          <StatTile label="Upcoming" value={counts.upcoming} icon={CalendarClock} tone="blue" />
          <StatTile label="Booked by the agent" value={byAgent} icon={Bot} tone="green" />
          <StatTile label="Moved" value={counts.moved} icon={History} tone="purple" />
        </div>
      )}

      <SectionCard title="Meetings">
        <MeetingsBoard state={state} />
      </SectionCard>
    </div>
  );
}

/** A small calendar in Google Calendar's colours. */
function GoogleCalendarIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-5" aria-hidden>
      <path fill="#fff" d="M6 6h12v12H6z" />
      <path fill="#4285F4" d="M6 2h12v4H2a4 4 0 0 1 4-4Z" />
      <path fill="#1967D2" d="M18 2a4 4 0 0 1 4 4h-4z" />
      <path fill="#FBBC04" d="M18 6h4v12h-4z" />
      <path fill="#34A853" d="M6 18h12v4H6a4 4 0 0 1-4-4z" />
      <path fill="#4285F4" d="M2 6h4v12H2z" />
      <path fill="#EA4335" d="M18 18h4l-4 4z" />
      <text x="12" y="15.4" textAnchor="middle" fontSize="9" fontWeight="700" fill="#4285F4">
        31
      </text>
    </svg>
  );
}
