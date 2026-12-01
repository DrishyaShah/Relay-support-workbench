import type { Metadata } from "next";
import { EvaluationLab } from "./lab";

export const metadata: Metadata = { title: "Evaluation lab — Relay" };

export default function EvaluationLabPage() {
  return <EvaluationLab />;
}
