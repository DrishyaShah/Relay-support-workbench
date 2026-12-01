import type { Metadata } from "next";
import "./globals.css";
import "./chat.css";
export const metadata: Metadata = {
  title: "Relay — Knowledge workspace",
  description:
    "Understand webhook delivery. Answers grounded in Relay documentation.",
};
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
