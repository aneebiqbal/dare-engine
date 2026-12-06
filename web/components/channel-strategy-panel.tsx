"use client";

/**
 * The Strategy tab body (Agent D): the questionnaire until it is finished
 * (or while the creator changes answers), then the strategy review.
 *
 * Props:
 *   channelId  the creator channel.
 *   onChanged  called after the strategy changed (approve, discard, edit,
 *              a finished intelligence job) so the shell can reload health.
 */
import { useEffect, useState } from "react";
import { profileApi } from "@/lib/channel-profile-api";
import { ChannelProfileQuestionnaire } from "./channel-profile-questionnaire";
import { ChannelStrategyReview } from "./channel-strategy-review";
import { PersonaWorkspace } from "./persona";
import { Skeleton } from "./ui";

export function ChannelStrategyPanel({ channelId, onChanged }: { channelId: string; onChanged?: () => void }) {
  const [mode, setMode] = useState<"loading" | "questions" | "review">("loading");
  const [bump, setBump] = useState(0);

  useEffect(() => {
    let live = true;
    Promise.all([profileApi.questionnaire(channelId), profileApi.strategy(channelId)])
      .then(([q, s]) => {
        if (!live) return;
        // Straight to the review when there is something to review.
        setMode(q.complete || s.approved || s.draft ? "review" : "questions");
      })
      .catch(() => live && setMode("review"));
    return () => {
      live = false;
    };
  }, [channelId]);

  if (mode === "loading") return <Skeleton className="h-64" />;
  if (mode === "questions")
    return (
      <div className="flex flex-col gap-4">
        <ChannelProfileQuestionnaire
          channelId={channelId}
          onCompleted={() => {
            setMode("review");
            setBump((n) => n + 1);
            onChanged?.();
          }}
          onCancel={() => setMode("review")}
        />
      </div>
    );
  return (
    <div className="flex flex-col gap-8">
      <ChannelStrategyReview
        channelId={channelId}
        refreshKey={bump}
        onOpenQuestionnaire={() => setMode("questions")}
        onChanged={onChanged}
      />
      {/* Round 4 (agent B): the creator persona, playbook and reference creators. */}
      <PersonaWorkspace channelId={channelId} allowFixtures={process.env.NEXT_PUBLIC_ALLOW_FIXTURES === "1"} />
    </div>
  );
}
