import type { Metadata } from "next";
import { Dashboard } from "./dashboard";

export const metadata: Metadata = {
  title: "Relay AI evaluations",
  description:
    "Explore recorded model comparisons and delivery diagnosis evaluations.",
};

export default function Evaluations() {
  return <Dashboard />;
}
