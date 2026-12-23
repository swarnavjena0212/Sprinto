/**
 * One Apple system colour per product area, shown as a small filled tile with a white glyph —
 * the way System Settings marks its sections — so colour tells you where you are without
 * painting whole surfaces.
 */
export interface SectionColor {
  /** Filled tile: sidebar and section headers. */
  chip: string;
  /** Soft tint + coloured glyph, for icons inside white cards. */
  soft: string;
}

export const SECTION_COLORS: Record<string, SectionColor> = {
  "/": { chip: "glyph glyph-ink", soft: "bg-slate-100 text-slate-800" },
  "/discovery": { chip: "glyph glyph-blue", soft: "bg-indigo-50 text-indigo-600" },
  "/qualification": { chip: "glyph glyph-cyan", soft: "bg-sky-50 text-sky-700" },
  "/signals": { chip: "glyph glyph-green", soft: "bg-emerald-50 text-emerald-700" },
  "/research": { chip: "glyph glyph-teal", soft: "bg-sky-50 text-sky-700" },
  "/contacts": { chip: "glyph glyph-purple", soft: "bg-violet-50 text-violet-700" },
  "/outreach": { chip: "glyph glyph-pink", soft: "bg-rose-50 text-rose-700" },
  "/meetings": { chip: "glyph glyph-indigo", soft: "bg-indigo-50 text-indigo-700" },
  "/wall": { chip: "glyph glyph-orange", soft: "bg-amber-50 text-amber-700" },
  "/activity": { chip: "glyph glyph-orange", soft: "bg-amber-50 text-amber-700" },
  "/settings": { chip: "glyph glyph-gray", soft: "bg-slate-100 text-slate-700" },
};

export function sectionColor(href: string): SectionColor {
  return SECTION_COLORS[href] ?? SECTION_COLORS["/"];
}
