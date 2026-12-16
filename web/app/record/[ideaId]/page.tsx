import { RecordingStudio } from "@/components/creator/recording-studio";
import { requireUser } from "@/lib/server";

export const dynamic = "force-dynamic";

/**
 * The recording studio (Mission 027): the demonstration is the canvas, the
 * guidance is one line, and the capture controls are compact and real.
 */
export default async function RecordPage({ params }: { params: Promise<{ ideaId: string }> }) {
  await requireUser();
  const { ideaId } = await params;
  return (
    <div className="mx-auto w-full max-w-[110rem] px-4 py-6 sm:px-6">
      <RecordingStudio ideaId={ideaId} />
    </div>
  );
}