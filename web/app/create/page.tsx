import { AppPage } from "@/components/app-page";
import { Create } from "@/components/create";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function CreatePage({
  searchParams,
}: {
  searchParams: Promise<{ channel?: string; idea?: string }>;
}) {
  const user = await requireUser();
  const { channel, idea } = await searchParams;
  return (
    <AppPage user={user} eyebrow="Create" title="What is worth creating today?" header={false}>
      <Create initialChannel={channel ?? ""} initialIdea={idea ?? ""} />
    </AppPage>
  );
}
