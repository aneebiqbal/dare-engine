import { AppPage } from "@/components/app-page";
import { ConnectComputer } from "@/components/connect-computer";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

export default async function SettingsDevicesPage() {
  const user = await requireUser();
  return (
    <AppPage user={user} eyebrow="Settings" title="Your computers" header={false}>
      <ConnectComputer />
    </AppPage>
  );
}
