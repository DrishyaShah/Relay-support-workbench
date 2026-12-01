import type { Metadata } from "next";
import { SupportWorkbench } from "./workbench";
import "./support.css";

export const metadata: Metadata = {
  title: "Relay — Support workbench",
};

export default function SupportPage() {
  return <SupportWorkbench />;
}
