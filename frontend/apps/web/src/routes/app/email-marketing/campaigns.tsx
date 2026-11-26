import { createFileRoute } from "@tanstack/react-router";

import { MarketingPage } from "@/features/email-marketing/pages";

export const Route = createFileRoute("/app/email-marketing/campaigns")({
  component: () => <MarketingPage section="campaigns" />,
});
