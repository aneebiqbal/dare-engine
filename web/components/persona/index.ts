// Round 4, agent B: creator persona, reference creators, channel playbook.
// Mount with a channel id; each component loads and saves its own data.
//   <PersonaReview channelId onChanged? compact? />
//   <CompetitorProfiles channelId allowFixtures? onChanged? />
//   <ChannelPlaybookView channelId refreshKey? />
//   <PersonaWorkspace channelId allowFixtures? />   (all three, wired together)
export { PersonaReview, StatusBadge } from "./persona-review";
export { CompetitorProfiles } from "./competitor-profiles";
export { ChannelPlaybookView } from "./playbook-view";
export { PersonaWorkspace } from "./persona-workspace";
export { personaApi } from "./api";
export type { PersonaView, PersonaField, CompetitorProfile, ChannelPlaybook } from "./api";
