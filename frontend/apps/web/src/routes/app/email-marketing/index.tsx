import { createFileRoute, redirect } from "@tanstack/react-router";

export const Route = createFileRoute("/app/email-marketing/")({
  beforeLoad: () => { throw redirect({ to: "/app/email-marketing/templates" }); },
});
