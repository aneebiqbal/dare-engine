import { RecordCoach } from "@/components/record-coach";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/** Guided recording session: no app chrome, one shot at a time. */
export default async function RecordPage({ params }: { params: Promise<{ ideaId: string }> }) {
  await requireUser();
  const { ideaId } = await params;
  return <RecordCoach ideaId={ideaId} />;
}
