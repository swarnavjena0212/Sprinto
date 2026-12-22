import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function SectionCard({
  title,
  description,
  action,
  children,
  className,
  id,
}: {
  id?: string;
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      id={id}
      className={cn("rounded-[24px] bg-white shadow-[var(--shadow-card)]", className)}
    >
      <header className="flex items-start justify-between gap-4 px-6 pt-6 pb-4">
        <div className="min-w-0">
          <h2 className="flex flex-wrap items-center gap-2 text-[19px] font-semibold text-slate-900">
            {title}
          </h2>
          {description && (
            <p className="mt-1 max-w-2xl text-[14px] leading-relaxed text-slate-500">
              {description}
            </p>
          )}
        </div>
        {action}
      </header>
      <div className="px-6 pb-6">{children}</div>
    </section>
  );
}
