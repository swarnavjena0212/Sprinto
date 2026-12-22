import { DiscoveryForm } from "@/components/discovery/discovery-form";
import { PageHeader } from "@/components/shared/page-header";
import { getCompanies } from "@/lib/data-source";

export const metadata = { title: "Find companies" };

export default function DiscoveryPage() {
  const knownDomains = getCompanies().map((c) => c.domain);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Find companies"
        description="Add the company websites you want researched."
      />
      <DiscoveryForm knownDomains={knownDomains} />
    </div>
  );
}
