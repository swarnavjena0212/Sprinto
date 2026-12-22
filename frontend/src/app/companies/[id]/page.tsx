import { Suspense } from "react";
import { CompanyWorkspace } from "@/components/company/company-workspace";
import { getCompanies, getCompany } from "@/lib/data-source";

export function generateStaticParams() {
  return getCompanies().map((c) => ({ id: c.id }));
}

export async function generateMetadata({ params }: PageProps<"/companies/[id]">) {
  const { id } = await params;
  // Live (UUID) records load in the browser; their name is not known at render time.
  return { title: getCompany(id)?.name ?? "Company" };
}

/**
 * The route param is read inside <Suspense> so the page shell can be shared
 * across every company link and navigation stays instant (Next.js 16 Cache Components).
 */
export default function CompanyPage({ params }: PageProps<"/companies/[id]">) {
  return (
    <Suspense fallback={<CompanyWorkspaceSkeleton />}>
      <CompanyWorkspace params={params} />
    </Suspense>
  );
}

function CompanyWorkspaceSkeleton() {
  return (
    <div className="animate-pulse space-y-6" aria-busy="true" aria-label="Loading company">
      <div className="h-4 w-32 rounded bg-slate-200" />
      <div className="flex items-center gap-3">
        <div className="size-11 rounded-lg bg-slate-200" />
        <div className="space-y-2">
          <div className="h-6 w-48 rounded bg-slate-200" />
          <div className="h-4 w-64 rounded bg-slate-100" />
        </div>
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="h-72 rounded-xl bg-slate-100 lg:col-span-2" />
        <div className="h-72 rounded-xl bg-slate-100" />
      </div>
    </div>
  );
}
