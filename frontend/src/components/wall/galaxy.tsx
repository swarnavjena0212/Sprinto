import { BadgeCheck } from "lucide-react";
import type { PipelineRun } from "@/lib/api/types";
import { BoxTitle } from "./box-title";

const SIZE = 540;
const MID = SIZE / 2;
const NEAR = 124;
const FAR = 226;
const MAX_SHOWN = 12;
const MAX_NAME = 15;

const short = (name: string) =>
  name.length > MAX_NAME ? `${name.slice(0, MAX_NAME - 1).trimEnd()}…` : name;

/** The company's name, or its website when the name read there clearly belongs to something else. */
function nameOf({ name, domain }: { name: string; domain: string }) {
  const plain = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");
  return plain(name).includes(plain(domain).slice(0, 4)) ? name : domain;
}

const gcd = (a: number, b: number): number => (b ? gcd(b, a % b) : a);

/** Even places around the circle, jumping about a third each time so equal scores spread out. */
function angleOf(i: number, count: number) {
  let jump = Math.max(1, Math.round(count * 0.3));
  while (gcd(jump, count) !== 1) jump++;
  return ((((i * jump) % count) / count) * 360 - 90) * (Math.PI / 180);
}

/** Strong blue for a high score, pale for a low one. `near` runs from 1 (best) to 0. */
function look(near: number) {
  if (near > 0.85) return { fill: "#0071e3", text: "#fff", size: 27 };
  if (near > 0.5) return { fill: "#94c2ff", text: "#002651", size: 24 };
  return { fill: "#e0edff", text: "#004f9e", size: 21 };
}

/**
 * Companies around Sprinto. The distance comes from the score and nothing else, so a higher score
 * is always nearer and equal scores are equally far. The score is written on each one.
 */
export function Galaxy({ run }: { run: PipelineRun | null | undefined }) {
  const list = (run?.companies ?? [])
    .flatMap((c) =>
      c.score === null ? [] : [{ id: c.company_id, name: nameOf(c), score: c.score }],
    )
    .sort((a, b) => b.score - a.score || a.name.localeCompare(b.name))
    .slice(0, MAX_SHOWN);
  const best = list[0]?.score ?? 100;
  const range = Math.max(1, best - (list.at(-1)?.score ?? 0));

  return (
    <section aria-label="Best fits" className="wall-box flex min-h-0 flex-col p-5">
      <BoxTitle icon={BadgeCheck} glyph="glyph-cyan">
        Closer to Sprinto = better fit
      </BoxTitle>
      <svg
        viewBox={`0 0 ${SIZE} ${SIZE}`}
        role="img"
        aria-label={`Fit scores: ${list.map((c) => `${c.name} ${c.score}`).join(", ")}`}
        className="mx-auto min-h-0 w-full max-w-[560px] flex-1"
      >
        <defs>
          <radialGradient id="wall-halo">
            <stop offset="0" stopColor="#6e5ce6" stopOpacity=".24" />
            <stop offset="1" stopColor="#d23ca8" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="wall-sun" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="var(--brand-a)" />
            <stop offset=".55" stopColor="var(--brand-b)" />
            <stop offset="1" stopColor="var(--brand-c)" />
          </linearGradient>
        </defs>
        <circle cx={MID} cy={MID} r={FAR} fill="url(#wall-halo)" />
        {[NEAR, (NEAR + FAR) / 2, FAR].map((r) => (
          <circle
            key={r}
            cx={MID}
            cy={MID}
            r={r}
            fill="none"
            stroke="#c7c7dd"
            strokeDasharray="3 7"
            strokeLinecap="round"
          />
        ))}
        <circle cx={MID} cy={MID} r={58} fill="url(#wall-sun)" className="wall-breathe" />
        <text x={MID} y={MID + 8} textAnchor="middle" fontSize={25} fontWeight={700} fill="#fff">
          Sprinto
        </text>
        {list.map((c, i) => {
          const near = 1 - (best - c.score) / range;
          const r = FAR - near * (FAR - NEAR);
          const angle = angleOf(i, list.length);
          const { fill, text, size } = look(near);
          return (
            <g
              key={c.id}
              className="wall-planet"
              style={{
                transform: `translate(${Math.round(MID + r * Math.cos(angle))}px, ${Math.round(MID + r * Math.sin(angle))}px)`,
              }}
            >
              <title>{`${c.name}: ${c.score} out of 100`}</title>
              <circle r={size} fill={fill} stroke="#fff" strokeWidth={3} />
              <text y={6} textAnchor="middle" fontSize={17} fontWeight={700} fill={text}>
                {c.score}
              </text>
              <text
                y={size + 16}
                textAnchor="middle"
                fontSize={13.5}
                fontWeight={600}
                fill="#1d1d1f"
                stroke="#fff"
                strokeWidth={4}
                paintOrder="stroke"
              >
                {short(c.name)}
              </text>
            </g>
          );
        })}
      </svg>
    </section>
  );
}
