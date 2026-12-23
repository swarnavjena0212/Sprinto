import {
  BadgeCheck,
  Brain,
  CalendarCheck,
  CircleAlert,
  ListChecks,
  MessageCircleReply,
  NotebookPen,
  PenLine,
  Send,
  VolumeX,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Big, Waiting } from "./bits";
import { Box } from "./box-title";
import { clock, type LogEntry, type LogKind } from "./story";

const LOOK: Record<LogKind, { icon: LucideIcon; glyph: string }> = {
  find: { icon: BadgeCheck, glyph: "glyph-blue" },
  write: { icon: PenLine, glyph: "glyph-pink" },
  send: { icon: Send, glyph: "glyph-indigo" },
  reply: { icon: MessageCircleReply, glyph: "glyph-orange" },
  read: { icon: Brain, glyph: "glyph-purple" },
  meet: { icon: CalendarCheck, glyph: "glyph-green" },
  silent: { icon: VolumeX, glyph: "glyph-ink" },
  note: { icon: NotebookPen, glyph: "glyph-teal" },
  problem: { icon: CircleAlert, glyph: "glyph-red" },
};
const MAX_SHOWN = 40;
const ON_TILE = 3;

/** Everything the agent did, newest first. Staying silent is a choice, so it stands out. */
export function LogBox({ log }: { log: LogEntry[] }) {
  return (
    <Box
      title="Action log"
      icon={ListChecks}
      glyph="glyph-cyan"
      tint="#1e9ad6"
      tall
      face={
        log.length === 0 ? (
          <Big>–</Big>
        ) : (
          <ol className="w-full space-y-3 text-left">
            {log.slice(0, ON_TILE).map((e) => (
              <li key={e.id} className="wall-pop flex items-center gap-3">
                <Dot kind={e.kind} />
                <span className="truncate text-[16px] font-medium text-slate-900">{e.text}</span>
              </li>
            ))}
          </ol>
        )
      }
    >
      {log.length === 0 ? (
        <Waiting icon={ListChecks}>Every step appears here</Waiting>
      ) : (
        <ol tabIndex={0} className="wall-scroll flex-1">
          {log.slice(0, MAX_SHOWN).map((e) => {
            return (
              <li
                key={e.id}
                className={cn(
                  "wall-pop wall-step relative flex items-start gap-3 pb-3",
                  e.kind === "silent" && "wall-silent",
                )}
              >
                <Dot kind={e.kind} />
                <div className="min-w-0 flex-1">
                  <p className="line-clamp-2 text-[14.5px] leading-snug font-medium text-slate-900">
                    {e.text}
                  </p>
                  <p className="truncate text-[12.5px] text-slate-600">
                    {clock(e.at)}
                    {e.about && ` · ${e.about}`}
                  </p>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </Box>
  );
}

function Dot({ kind }: { kind: LogKind }) {
  const { icon: Icon, glyph } = LOOK[kind];
  return (
    <span
      className={cn("glyph flex size-8 shrink-0 items-center justify-center rounded-full", glyph)}
    >
      <Icon aria-hidden className="size-4" strokeWidth={2.3} />
    </span>
  );
}
