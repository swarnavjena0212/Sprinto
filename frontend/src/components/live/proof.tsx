import type { ReactNode } from "react";
import { ExternalLink, ShieldCheck } from "lucide-react";
import type { RunTop } from "@/lib/api/types";

type Item = RunTop["proof"][number];

/** Opens the page at the quoted words: Chrome scrolls to them and highlights them. */
export function linkTo({ url, quote }: Pick<Item, "url" | "quote">): string {
  const words = quote.replace(/…$/, "").trim().split(/\s+/);
  const part = (w: string[]) => encodeURIComponent(w.join(" ")).replaceAll("-", "%2D");
  const text =
    words.length <= 6 ? part(words) : `${part(words.slice(0, 3))},${part(words.slice(-3))}`;
  return `${url.split("#")[0]}#:~:text=${text}`;
}

const site = (url: string) => new URL(url).hostname.replace(/^www\./, "");

function Mark({ n }: { n: number }) {
  return (
    <span className="inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-emerald-700 text-[12px] font-semibold text-white">
      {n}
    </span>
  );
}

/** The email, with each proven fact marked by the number of its proof below. */
export function EmailText({ body, proof }: { body: string; proof: Item[] }) {
  const parts: ReactNode[] = [];
  let at = 0;
  proof.forEach((p, i) => {
    const start = p.about === "email" ? body.indexOf(p.phrase, at) : -1;
    if (start < 0) return;
    const end = start + p.phrase.length;
    parts.push(
      body.slice(at, start),
      <mark key={i} className="rounded bg-emerald-500/15 px-0.5 text-slate-900">
        {body.slice(start, end)}
        <sup className="ml-0.5 text-[11px] font-semibold text-emerald-800">{i + 1}</sup>
      </mark>,
    );
    at = end;
  });
  return (
    <p className="mt-2 text-[15.5px] leading-relaxed whitespace-pre-wrap text-slate-800">
      {parts}
      {body.slice(at)}
    </p>
  );
}

/** What the email says about them, next to their own words. */
export function Proof({ items }: { items: Item[] }) {
  if (items.length === 0) return null;
  return (
    <section
      aria-label="Proof"
      className="max-w-3xl rounded-2xl border border-emerald-700/20 px-5 py-4"
    >
      <h4 className="flex items-center gap-2 text-[16px] font-semibold text-slate-900">
        <ShieldCheck className="size-5 text-emerald-700" /> Proof from their website
      </h4>
      <ol className="mt-3 space-y-4">
        {items.map((p, i) => (
          <li key={`${p.about}-${p.phrase}`} className="flex gap-3 text-[15px] leading-relaxed">
            <Mark n={i + 1} />
            <div className="min-w-0">
              <p className="text-slate-600">
                {p.about === "person" ? `Why ${p.phrase}` : `The email says “${p.phrase}”`}
              </p>
              <p className="mt-0.5 break-words text-slate-900">Their website: “{p.quote}”</p>
              <a
                href={linkTo(p)}
                target="_blank"
                rel="noreferrer"
                className="mt-0.5 inline-flex items-center gap-1.5 font-medium text-blue-700 hover:underline"
              >
                See it on {site(p.url)} <ExternalLink className="size-3.5" />
              </a>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
