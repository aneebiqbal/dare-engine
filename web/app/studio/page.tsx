import { AppPage } from "@/components/app-page";
import { StudioHub } from "@/components/creator/studio";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function StudioPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Studio" title="Script Studio" header={false}>
      <StudioHub />
    </AppPage>
  );
}
