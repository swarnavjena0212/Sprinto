import { ArrowUpRight, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";

/** Opens the live wall in its own tab, so the work page stays where it is. */
export function OpenWallButton() {
  return (
    <Button asChild size="lg" className="shadow-lg shadow-indigo-600/25">
      <a href="/wall" target="_blank" rel="noopener">
        <Sparkles /> Live dashboard <ArrowUpRight />
      </a>
    </Button>
  );
}
