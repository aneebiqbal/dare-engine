import type { Metadata } from "next";
import { Page } from "@/components/page";
import { Card, Eyebrow } from "@/components/ui";
import { SITE_URL } from "@/components/landing/content";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Privacy policy | Clipdesk",
  description:
    "What Clipdesk stores, why, and the controls you have. Local-first by design; the landing page counts anonymous clicks only.",
  alternates: { canonical: `${SITE_URL}/privacy` },
  openGraph: {
    title: "Privacy policy | Clipdesk",
    description: "What Clipdesk stores and the controls you have.",
    url: `${SITE_URL}/privacy`,
  },
  robots: { index: true, follow: true },
};

export default function Privacy() {
  return (
    <Page eyebrow="Draft" title="Privacy policy">
      <Card>
        <div className="flex flex-col gap-4">
          <Eyebrow>Draft for legal review</Eyebrow>
          <p className="text-sm leading-relaxed text-muted">
            This document is a draft. It is not legal advice and is not final.
          </p>
          <ul className="list-disc pl-5 text-sm text-muted">
            <li>We store your provider subject id, display name and channel id.</li>
            <li>
              We store the email address you sign in with, to identify your account. We do not
              store payment details.
            </li>
            <li>You can export or delete your data from Settings.</li>
          </ul>
          <Eyebrow>Launch list and landing page</Eyebrow>
          <ul className="list-disc pl-5 text-sm text-muted">
            <li>
              If you join the launch list, we store the email address you enter and the time you
              entered it. Nothing else about you is stored with it: no IP address, no browser
              details.
            </li>
            <li>
              The address is used for one purpose: to tell you when Clipdesk launches. It is kept
              until that announcement has been sent or until you ask for it to be removed,
              whichever comes first. Removal requests go through the contact route shown on the
              landing page.
            </li>
            <li>
              The landing page counts clicks on its main actions as daily totals. The counts have
              no cookies and no visitor identifiers, and nothing is counted when your browser sends
              Do Not Track or Global Privacy Control.
            </li>
          </ul>
        </div>
      </Card>
    </Page>
  );
}
