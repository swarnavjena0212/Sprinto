"use client";

import { useEffect, useRef, useState } from "react";
import {
  CalendarCheck,
  CalendarX,
  MessageCircleReply,
  Send,
  type LucideIcon,
} from "lucide-react";

export interface Milestones {
  sent?: number;
  replied?: number;
  booked?: number;
  cancelled?: number;
}

/** Best news last: when several change at once, the last one is shown. */
const NEWS: { key: keyof Milestones; text: string; icon: LucideIcon; color: string; party: boolean }[] =
  [
    { key: "cancelled", text: "Meeting cancelled", icon: CalendarX, color: "#e0281e", party: false },
    { key: "sent", text: "Email sent", icon: Send, color: "#e0337f", party: true },
    { key: "replied", text: "New reply", icon: MessageCircleReply, color: "#d97400", party: true },
    { key: "booked", text: "Meeting booked", icon: CalendarCheck, color: "#248a3d", party: true },
  ];
const COLORS = ["#0071e3", "#6e5ce6", "#d23ca8", "#32ade6", "#34c759", "#ff9500"];
const PIECES = 48;
const SHOW_MS = 3_600;

/** Fills the screen for a moment when a number goes up while people watch. */
export function Celebrate({ now }: { now: Milestones }) {
  const before = useRef<Milestones>({});
  const [show, setShow] = useState<{ id: number; news: (typeof NEWS)[number] } | null>(null);
  const { sent, replied, booked, cancelled } = now;

  useEffect(() => {
    const next: Milestones = { sent, replied, booked, cancelled };
    const old = before.current;
    before.current = { ...old, ...next };
    const news = NEWS.findLast(({ key }) => {
      const [a, b] = [old[key], next[key]];
      return a !== undefined && b !== undefined && b > a;
    });
    if (!news) return;
    // Not cleared on the next change: that change replaces it, and the last timer ends it.
    const frame = requestAnimationFrame((id) => {
      setShow({ id, news });
      setTimeout(() => setShow((s) => (s?.id === id ? null : s)), SHOW_MS);
    });
    return () => cancelAnimationFrame(frame);
  }, [sent, replied, booked, cancelled]);

  return (
    <div role="status" className="pointer-events-none fixed inset-0 z-50 overflow-hidden">
      {show && (
        <div key={show.id} className="absolute inset-0 flex items-center justify-center">
          {show.news.party &&
            Array.from({ length: PIECES }, (_, i) => {
              const angle = (i / PIECES) * 2 * Math.PI;
              const far = 24 + ((i * 7) % 5) * 7;
              return (
                <span
                  key={i}
                  aria-hidden
                  className="wall-confetti"
                  style={
                    {
                      background: COLORS[i % COLORS.length],
                      "--x": `${Math.cos(angle) * far}vmax`,
                      "--y": `${Math.sin(angle) * far * 0.7}vmax`,
                      "--r": `${(i * 97) % 720}deg`,
                    } as React.CSSProperties
                  }
                />
              );
            })}
          <p
            className="wall-news flex items-center gap-5 rounded-[36px] px-10 py-7 text-[44px] font-semibold tracking-[-0.03em] text-slate-900"
            style={{ boxShadow: `0 0 120px ${show.news.color}88` }}
          >
            <show.news.icon aria-hidden className="size-14" style={{ color: show.news.color }} />
            {show.news.text}
          </p>
        </div>
      )}
    </div>
  );
}
