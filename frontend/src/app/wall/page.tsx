import type { Metadata } from "next";
import { Wall } from "@/components/wall/wall";
import "./wall.css";

export const metadata: Metadata = { title: "Live dashboard" };

/** The whole process on one screen, for people watching. Read-only, always real data. */
export default function WallPage() {
  return <Wall />;
}
