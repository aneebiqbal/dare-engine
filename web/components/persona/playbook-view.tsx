"use client";

/**
 * The channel's original Creative Playbook (round 4, agent B): signature
 * formats with their mechanism and example shape, why each fits this
 * creator (persona evidence), which principle it borrows from reference
 * creators (paraphrased, cited), storytelling and presentation rules.
 *
 * Props:
 *   channelId   the creator channel.
 *   refreshKey  optional; bump to reload (e.g. after a persona decision).
 */
import { useEffect, useState } from "react";
import { Badge, Card, Notice, Skeleton } from "../ui";
import { errorMessage, personaApi, type ChannelPlaybook } from "./api";

export function ChannelPlaybookView({ channelId, refreshKey = 0 }: { channelId: string; refreshKey?: number }) {
  const [pb, setPb] = useState<ChannelPlaybook | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    personaApi
      .playbook(channelId)
      .then((res) => live && (setPb(res), setError(null)))
      .catch((e) => live && setError(errorMessage(e, "Could not load the playbook")));
    return () => {
      live = false;
    };
  }, [channelId, refreshKey]);

  if (error) return <Notice tone="warn">{error}</Notice>;
  if (!pb) return <Skeleton className="h-48" />;
  return (
    <section className="flex flex-col gap-3" aria-label="Creative playbook">
      <header className="flex flex-col gap-1">
        <span className="folio">Creative playbook{pb.version ? ` · v${pb.version}` : ""}</span>
        <h2 className="text-lg font-semibold">{pb.identity ?? "Your signature formats"}</h2>
        {pb.exploratory ? <Badge tone="needs">exploratory — answer a few persona questions first</Badge> : null}
      </header>
      <div className="grid gap-3 md:grid-cols-2">
        {pb.signature_formats.map((f) => (
          <Card key={f.id} className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-2" data-format={f.id}>
              <h3 className="text-sm font-semibold">{f.name}</h3>
              <Badge tone={f.within_preferred_effort ? "success" : "needs"}>{f.effort} effort</Badge>
            </div>
            <p className="text-sm">{f.mechanism}</p>
            <p className="text-xs text-muted">
              <span className="folio">Shape</span> {f.example_shape}
            </p>
            {f.why.length ? (
              <ul className="text-[11px] text-muted">
                {f.why.map((w, i) => (
                  <li key={i}>• {w.text}</li>
                ))}
              </ul>
            ) : null}
            {f.learned_from.length ? (
              <ul className="text-[11px] text-muted">
                {f.learned_from.map((l, i) => (
                  <li key={i}>
                    Principle learned from {l.creator ?? "a reference creator"}
                    {l.origin === "fixture" ? " (fixture)" : ""}: {l.principle}
                  </li>
                ))}
              </ul>
            ) : null}
            <p className="text-[11px] text-muted">{f.originality}</p>
          </Card>
        ))}
      </div>
      <Card>
        <h3 className="mb-1 text-sm font-semibold">Storytelling</h3>
        <ul className="flex flex-col gap-1 text-sm">
          {pb.storytelling.map((s, i) => (
            <li key={i}>
              {s.pattern} <span className="text-[11px] text-muted">— {s.basis}</span>
            </li>
          ))}
        </ul>
        <h3 className="mb-1 mt-3 text-sm font-semibold">Presentation</h3>
        <ul className="flex flex-col gap-1 text-sm">
          {pb.presentation.map((s, i) => (
            <li key={i}>
              {s.pattern} <span className="text-[11px] text-muted">— {s.basis}</span>
            </li>
          ))}
        </ul>
      </Card>
      {pb.notes.map((n, i) => (
        <p key={i} className="text-[11px] text-muted">
          {n}
        </p>
      ))}
    </section>
  );
}
