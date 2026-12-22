"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Building, CornerDownLeft, FileText, Search } from "lucide-react";
import { getCompanies } from "@/lib/data-source";
import { MENU_ITEMS } from "@/lib/navigation";
import { cn } from "@/lib/utils";

interface Result {
  key: string;
  label: string;
  hint: string;
  href: string;
  kind: "company" | "page";
}

const MAX_RESULTS = 8;

export function GlobalSearch() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);

  // "/" or Ctrl/Cmd+K focuses search from anywhere.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement;
      const typing =
        target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable;
      if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        inputRef.current?.focus();
        setOpen(true);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const results = useMemo<Result[]>(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    const companies: Result[] = getCompanies()
      .filter((c) => [c.name, c.domain, c.industry].some((v) => v.toLowerCase().includes(q)))
      .map((c) => ({
        key: `c-${c.id}`,
        label: c.name,
        hint: `${c.industry} · ${c.domain}`,
        href: `/companies/${c.id}`,
        kind: "company",
      }));
    const pages: Result[] = MENU_ITEMS.filter((n) => n.label.toLowerCase().includes(q)).map((n) => ({
      key: `p-${n.href}`,
      label: n.label,
      hint: "Page",
      href: n.href,
      kind: "page",
    }));
    return [...companies, ...pages].slice(0, MAX_RESULTS);
  }, [query]);

  function go(result: Result) {
    router.push(result.href);
    setQuery("");
    setOpen(false);
    inputRef.current?.blur();
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Escape") {
      setOpen(false);
      inputRef.current?.blur();
      return;
    }
    if (!results.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => (i + 1) % results.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => (i - 1 + results.length) % results.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      go(results[Math.min(active, results.length - 1)]);
    }
  }

  const showPanel = open && query.trim().length > 0;

  return (
    <div className="relative w-full max-w-md">
      <Search className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-slate-500" />
      <input
        ref={inputRef}
        type="search"
        role="combobox"
        aria-expanded={showPanel}
        aria-controls="global-search-results"
        aria-label="Search companies and pages"
        placeholder="Search companies, domains, pages…"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={onKeyDown}
        className="h-9 w-full rounded-full border border-transparent bg-black/[0.05] pr-4 pl-10 text-[13.5px] outline-none transition-[background-color,box-shadow] placeholder:text-slate-500 focus:bg-white focus:shadow-[0_0_0_4px_rgb(0_113_227/0.18)]"
      />

      {showPanel && (
        <div
          id="global-search-results"
          role="listbox"
          className="absolute top-full right-0 left-0 z-50 material-thin mt-2 overflow-hidden rounded-2xl shadow-[var(--shadow-float)] ring-1 ring-black/[0.06]"
        >
          {results.length === 0 ? (
            <div className="px-3 py-6 text-center text-sm text-muted-foreground">
              No companies or pages match “{query.trim()}”.
            </div>
          ) : (
            <ul className="max-h-80 overflow-y-auto p-1">
              {results.map((r, i) => {
                const Icon = r.kind === "company" ? Building : FileText;
                return (
                  <li key={r.key} role="option" aria-selected={i === active}>
                    <button
                      type="button"
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => go(r)}
                      onMouseEnter={() => setActive(i)}
                      className={cn(
                        "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm",
                        i === active ? "bg-slate-100" : "",
                      )}
                    >
                      <Icon className="size-4 shrink-0 text-slate-500" />
                      <span className="font-medium">{r.label}</span>
                      <span className="truncate text-xs text-muted-foreground">{r.hint}</span>
                      {i === active && (
                        <CornerDownLeft className="ml-auto size-3.5 shrink-0 text-slate-500" />
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          <div className="border-t bg-slate-50 px-3 py-1.5 text-xs text-muted-foreground">
            Searching sample data
          </div>
        </div>
      )}
    </div>
  );
}
