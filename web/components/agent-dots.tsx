import type { CSSProperties } from "react";

/**
 * The always-on agent presence: three dots, the middle one the Brain's lime
 * "thought". Idle it breathes slowly; when work is running it quickens and the
 * outer dots follow. Always rendered — the agent is never "off", only idle.
 */
export function AgentDots({
  working = false,
  className = "",
  label,
}: {
  working?: boolean;
  className?: string;
  label?: string;
}) {
  return (
    <span
      className={`agent-dots ${working ? "is-working" : ""} ${className}`}
      role="img"
      aria-label={label ?? (working ? "Agent working" : "Agent idle")}
      style={{ "--agent-gap": "4px" } as CSSProperties}
    >
      <span />
      <span />
      <span />
    </span>
  );
}
