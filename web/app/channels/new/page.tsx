import { Suspense } from "react";

import { AppPage } from "@/components/app-page";
import { ChannelNew } from "@/components/channels";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function NewChannelPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Workspace" title="Add a channel" header={false}>
      <Suspense fallback={null}>
        <ChannelNew />
      </Suspense>
    </AppPage>
  );
}
