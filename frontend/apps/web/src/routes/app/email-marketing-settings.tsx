import { createFileRoute } from "@tanstack/react-router";

import { EmailMarketingWorkspaces } from "@/features/email-marketing/workspaces";

export const Route = createFileRoute("/app/email-marketing-settings")({
  component: EmailMarketingWorkspaces,
});
