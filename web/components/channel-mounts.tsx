"use client";

/**
 * Round-4 mount points of the channel workspace (agent H).
 *
 * Each export below is the ONE place where another workstream's component
 * mounts into a channel view. The integrator wires a component by importing it
 * here and returning it in place of `fallback` — no other file changes. Until
 * then each mount renders its `fallback`: real, working content built from
 * existing routes and data (never a "pending" marker, never sample data).
 *
 * The full map (file, export, props, data) is in docs/contracts/round4-H.md.
 *
 *   PersonaMount          ← web/components/persona/persona-panel.tsx        PersonaPanel        (B)
 *   CompetitorsMount      ← web/components/persona/competitors-panel.tsx    CompetitorsPanel    (B)
 *   TopicIntelMount       ← web/components/topic-intel/topic-intel.tsx      TopicIntel          (C)
 *   AudienceProblemsMount ← web/components/topic-intel/audience-problems.tsx AudienceProblems   (C)
 *   CreativeLabMount      ← web/components/creative-lab/creative-lab.tsx    CreativeLab         (D)
 *   ScriptStudioMount     ← web/components/script/script-workspace.tsx      ScriptWorkspace     (E)
 *   SkillsMount           ← web/components/skills/skills-panel.tsx          SkillsPanel         (F)
 *   LearningMount         ← web/components/learning/learning-panel.tsx      LearningPanel       (F)
 *   ExecutionMount        ← web/components/execution-center.tsx             ExecutionCenter     (G)
 *   RecordingMount        ← web/components/recording/recording-workspace.tsx RecordingWorkspace (I)
 *   EditingMount          ← web/components/recording/editing-workspace.tsx  EditingWorkspace    (I)
 */

import type { ReactNode } from "react";
import { MountPoint } from "./studio-kit";

type Base = {
  channelId: string;
  /** Re-read the channel workspace after a write (`reload(true)` skips the cache). */
  onChanged?: () => void;
  /** Working content shown until the workstream's component is wired here. */
  fallback: ReactNode;
};

/** B — the channel's creator persona: identity, personality, formats, boundaries (contract 1). */
export function PersonaMount({ channelId, onChanged, fallback }: Base) {
  void channelId;
  void onChanged;
  return <MountPoint contract="persona/persona-panel.tsx#PersonaPanel">{fallback}</MountPoint>;
}

/** B — competitor and reference-channel intelligence. */
export function CompetitorsMount({ channelId, fallback }: Base) {
  void channelId;
  return <MountPoint contract="persona/competitors-panel.tsx#CompetitorsPanel">{fallback}</MountPoint>;
}

/** C — per-topic research intelligence: evidence, sources, what was found. */
export function TopicIntelMount({ channelId, onChanged, fallback }: Base) {
  void channelId;
  void onChanged;
  return <MountPoint contract="topic-intel/topic-intel.tsx#TopicIntel">{fallback}</MountPoint>;
}

/** C — the audience problem map (contract 3): real problems with attributed evidence. */
export function AudienceProblemsMount({ channelId, fallback }: Base) {
  void channelId;
  return <MountPoint contract="topic-intel/audience-problems.tsx#AudienceProblems">{fallback}</MountPoint>;
}

/** D — the creative lab: steer invention, mechanisms, humour, twists. */
export function CreativeLabMount({ channelId, onChanged, fallback }: Base) {
  void channelId;
  void onChanged;
  return <MountPoint contract="creative-lab/creative-lab.tsx#CreativeLab">{fallback}</MountPoint>;
}

/** E — the script studio for the channel's chosen idea (contract 5 scenes). */
export function ScriptStudioMount({
  channelId,
  ideaId,
  onChanged,
  fallback,
}: Base & { ideaId: string | null }) {
  void channelId;
  void ideaId;
  void onChanged;
  return <MountPoint contract="script/script-workspace.tsx#ScriptWorkspace">{fallback}</MountPoint>;
}

/** F — the skills this channel's pipeline runs (registry, versions, outcomes). */
export function SkillsMount({ channelId, fallback }: Base) {
  void channelId;
  return <MountPoint contract="skills/skills-panel.tsx#SkillsPanel">{fallback}</MountPoint>;
}

/** F — what the channel has learned from feedback (creative memory, contract 2). */
export function LearningMount({ channelId, fallback }: Base) {
  void channelId;
  return <MountPoint contract="learning/learning-panel.tsx#LearningPanel">{fallback}</MountPoint>;
}

/** G — live execution for this channel: workflows, model calls, hardware. */
export function ExecutionMount({ channelId, fallback }: Base) {
  void channelId;
  return <MountPoint contract="execution-center.tsx#ExecutionCenter">{fallback}</MountPoint>;
}

/** I — the recording workspace for the chosen script (contract 6 scene progress). */
export function RecordingMount({
  channelId,
  ideaId,
  fallback,
}: Base & { ideaId: string | null }) {
  void channelId;
  void ideaId;
  return <MountPoint contract="recording/recording-workspace.tsx#RecordingWorkspace">{fallback}</MountPoint>;
}

/** I — the editing workspace: import footage, edit, export. */
export function EditingMount({
  channelId,
  ideaId,
  fallback,
}: Base & { ideaId: string | null }) {
  void channelId;
  void ideaId;
  return <MountPoint contract="recording/editing-workspace.tsx#EditingWorkspace">{fallback}</MountPoint>;
}
