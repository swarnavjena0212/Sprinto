import { TabsList, TabsTrigger } from "@/components/ui/tabs";

/** Page-level tabs: one large pill per view. Wraps on a phone, so every view stays visible. */
export function PillTabs({ items }: { items: { value: string; label: string; count?: number }[] }) {
  return (
    <div>
      <TabsList className="h-auto! flex-wrap justify-start gap-1 rounded-[22px] bg-black/[0.05] p-1">
        {items.map((t) => (
          <TabsTrigger
            key={t.value}
            value={t.value}
            className="h-9 flex-none rounded-full px-4 text-[15px]"
          >
            {t.label}
            {!!t.count && <span className="text-slate-500 tabular-nums">{t.count}</span>}
          </TabsTrigger>
        ))}
      </TabsList>
    </div>
  );
}
