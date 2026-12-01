"use client";

import Link from "next/link";
import { useState } from "react";
import { ChatComparisons } from "./chat-comparisons";
import { DiagnosisScorecard } from "./diagnosis-scorecard";
import styles from "./results.module.css";

export function Dashboard() {
  const [view, setView] = useState<"chat" | "diagnosis">("chat");
  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <nav className={styles.headerInner} aria-label="Relay">
          <Link href="/" className={styles.brand}>
            Relay <span>/ Evaluations</span>
          </Link>
          <div className={styles.headerLinks}>
            <Link href="/">Documentation</Link>
            <Link href="/support/evaluations" className={styles.labLink}>
              Staff lab <span aria-hidden="true">↗</span>
            </Link>
          </div>
        </nav>
      </header>
      <main className={styles.main}>
        <div className={styles.masthead}>
          <h1>Relay AI evaluations</h1>
          <div className={styles.segment} role="group" aria-label="Scorecard">
            <button
              aria-pressed={view === "chat"}
              onClick={() => setView("chat")}
            >
              Chat
            </button>
            <button
              aria-pressed={view === "diagnosis"}
              onClick={() => setView("diagnosis")}
            >
              Delivery diagnosis
            </button>
          </div>
        </div>
        {view === "chat" ? <ChatComparisons /> : <DiagnosisScorecard />}
      </main>
    </div>
  );
}
