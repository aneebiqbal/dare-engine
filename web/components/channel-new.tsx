"use client";

import { useSearchParams } from "next/navigation";
import { ChannelWizard } from "./channel-wizard";
import { ChannelPersonaEditor } from "./channels";

/** `/channels/new` is the wizard; `?channel=<id>` keeps the older deep link
 *  to the persona/strategy editor working. */
export function ChannelNewEntry() {
  const editing = useSearchParams().get("channel");
  return editing ? <ChannelPersonaEditor channelId={editing} /> : <ChannelWizard />;
}
