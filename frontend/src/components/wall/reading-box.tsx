import { Brain, Quote } from "lucide-react";
import { Big, Waiting } from "./bits";
import { Box } from "./box-title";
import { LABELS, type Reading } from "./story";

/** How the agent understood the newest reply: the label, why, and their exact words. */
export function ReadingBox({ latest }: { latest: Reading | undefined }) {
  const look = latest && LABELS[latest.status];
  return (
    <Box
      title="Agent’s reading"
      icon={Brain}
      glyph="glyph-purple"
      tint="#9a3fd0"
      face={
        latest && look ? (
          <p
            key={latest.id}
            className="wall-pop max-w-full rounded-[22px] px-6 py-4 text-[27px] leading-tight font-semibold tracking-[-0.025em] text-white"
            style={{ background: look.to }}
          >
            {look.label}
          </p>
        ) : (
          <Big>–</Big>
        )
      }
      aside={
        latest && (
          <span className="truncate text-[13.5px] font-medium text-slate-600">
            {latest.company}
          </span>
        )
      }
    >
      {!latest || !look ? (
        <Waiting icon={Brain}>How it reads each reply</Waiting>
      ) : (
        <div key={latest.id} className="wall-pop flex min-h-0 flex-1 flex-col gap-5">
          <p
            className="rounded-[16px] px-4 py-2.5 text-[23px] leading-tight font-semibold tracking-[-0.02em] text-white"
            style={{
              background: `linear-gradient(120deg, ${look.to}, color-mix(in srgb, ${look.to} 70%, ${look.from}))`,
            }}
          >
            {look.label}
          </p>
          {latest.quote && (
            <blockquote className="flex gap-2 text-[22px] leading-snug font-medium text-slate-900">
              <Quote aria-hidden className="mt-0.5 size-4 shrink-0" style={{ color: look.to }} />
              <span>“{latest.quote}”</span>
            </blockquote>
          )}
          {latest.reason && (
            <p className="text-[17px] leading-snug text-slate-600">{latest.reason}</p>
          )}
        </div>
      )}
    </Box>
  );
}
