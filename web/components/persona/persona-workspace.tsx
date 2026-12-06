"use client";

/**
 * Persona, playbook and reference creators in one tabbed panel (round 4, agent B).
 * A persona decision or a discovery reloads the playbook.
 *
 * Props:
 *   channelId      the creator channel.
 *   allowFixtures  optional; passed to CompetitorProfiles (development stacks only).
 *   initialTab     optional; "persona" (default) | "playbook" | "competitors".
 */
import { useState } from "react";
import { Tabs } from "../ui";
import { CompetitorProfiles } from "./competitor-profiles";
import { PersonaReview } from "./persona-review";
import { ChannelPlaybookView } from "./playbook-view";

export function PersonaWorkspace({
  channelId,
  allowFixtures = false,
  initialTab = "persona",
}: {
  channelId: string;
  allowFixtures?: boolean;
  initialTab?: "persona" | "playbook" | "competitors";
}) {
  const [tab, setTab] = useState<string>(initialTab);
  const [bump, setBump] = useState(0);
  return (
    <div className="flex flex-col gap-4">
      <Tabs
        tabs={[
          { id: "persona", label: "Persona" },
          { id: "playbook", label: "Playbook" },
          { id: "competitors", label: "Reference creators" },
        ]}
        active={tab}
        onChange={setTab}
      />
      {tab === "persona" ? <PersonaReview channelId={channelId} onChanged={() => setBump((n) => n + 1)} /> : null}
      {tab === "playbook" ? <ChannelPlaybookView channelId={channelId} refreshKey={bump} /> : null}
      {tab === "competitors" ? (
        <CompetitorProfiles channelId={channelId} allowFixtures={allowFixtures} onChanged={() => setBump((n) => n + 1)} />
      ) : null}
    </div>
  );
}
