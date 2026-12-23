"use client";

import { useEffect, useRef, useState } from "react";
import { MessagesSquare } from "lucide-react";
import { cn } from "@/lib/utils";
import { CompanyLogo } from "@/components/shared/company-logo";
import { Big, Waiting } from "./bits";
import { Box } from "./box-title";
import { CountUp } from "./count-up";
import { clock, type Bubble } from "./story";

const MAX_FACES = 4;

/** Every email, ours in colour on the right and theirs on the left. The newest is always in view. */
export function ChatBox({ items, count }: { items: Bubble[]; count: number | undefined }) {
  const names = [...new Set(items.map((m) => m.company))].slice(0, MAX_FACES);
  return (
    <Box
      title="Conversations"
      icon={MessagesSquare}
      glyph="glyph-indigo"
      tint="#6e5ce6"
      tall
      face={
        <>
          <Big>
            <CountUp value={count} />
          </Big>
          {names.length > 0 && (
            <span aria-hidden className="mt-3 flex -space-x-2">
              {names.map((n) => (
                <CompanyLogo key={n} id={n} name={n} className="rounded-full ring-3 ring-white" />
              ))}
            </span>
          )}
        </>
      }
      aside={
        <span className="flex items-center gap-1.5 text-[13px] font-semibold text-slate-700">
          <span aria-hidden className="wall-dot bg-rose-500" /> Live
        </span>
      }
    >
      {items.length === 0 ? (
        <Waiting icon={MessagesSquare}>Emails and replies appear here</Waiting>
      ) : (
        <Messages items={items} />
      )}
    </Box>
  );
}

function Messages({ items }: { items: Bubble[] }) {
  const list = useRef<HTMLOListElement>(null);
  const last = items.at(-1)?.id;
  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [last]);
  return (
    <ol ref={list} tabIndex={0} className="wall-scroll flex flex-1 flex-col gap-4 pr-2">
      {items.map((m) => (
        <Message key={m.id} m={m} />
      ))}
    </ol>
  );
}

function Message({ m }: { m: Bubble }) {
  const [open, setOpen] = useState(false);
  return (
    <li
      className={cn(
        "wall-pop flex max-w-[88%] flex-col",
        m.ours ? "items-end self-end" : "self-start",
      )}
    >
      <p className="mb-1 px-2 text-[12.5px] font-medium text-slate-600">
        {m.ours ? `To ${m.company}` : <b className="font-semibold text-slate-900">{m.company}</b>} ·{" "}
        {clock(m.at)}
      </p>
      <button
        type="button"
        aria-expanded={open}
        title={open ? "Show less" : "Show the whole email"}
        onClick={() => setOpen(!open)}
        className={cn(
          "rounded-[20px] px-3.5 py-2.5 text-left text-[16px] leading-snug",
          m.ours
            ? "wall-ours rounded-br-md text-white"
            : "rounded-bl-md bg-slate-100 text-slate-900",
        )}
      >
        <span className={cn("break-words whitespace-pre-line", !open && "line-clamp-4")}>
          {m.body.replace(/\n{2,}/g, "\n")}
        </span>
      </button>
    </li>
  );
}
