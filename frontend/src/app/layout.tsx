import type { Metadata } from "next";
import { Geist_Mono, Inter } from "next/font/google";
import { AppSidebar } from "@/components/layout/sidebar-nav";
import { Topbar } from "@/components/layout/topbar";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import "./globals.css";

// Inter is the closest web match to SF Pro; Apple devices use SF Pro itself (see --font-sans).
const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
  axes: ["opsz"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    default: "Sprinto AI — Lead Intelligence",
    template: "%s · Sprinto AI",
  },
  description:
    "Company discovery, ICP qualification and outreach review for Sprinto's Growth Lead.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${inter.variable} ${geistMono.variable} antialiased`}>
      <body className="min-h-svh bg-background">
        <div className="aurora" aria-hidden />
        <TooltipProvider>
          <div className="flex min-h-svh">
            <AppSidebar />
            <div className="flex min-w-0 flex-1 flex-col">
              <Topbar />
              <main className="materialize mx-auto w-full max-w-[1200px] flex-1 px-5 py-8 sm:px-8 lg:px-12 lg:py-12">
                {children}
              </main>
            </div>
          </div>
          <Toaster position="bottom-center" />
        </TooltipProvider>
      </body>
    </html>
  );
}
