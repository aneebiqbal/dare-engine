import { Suspense } from "react";

import { AppPage } from "@/components/app-page";
import { ChannelNewEntry } from "@/components/channel-new";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function NewChannelPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Channels" title="Create a channel" header={false}>
      <Suspense fallback={null}>
        <ChannelNewEntry />
      </Suspense>
    </AppPage>
  );
}
