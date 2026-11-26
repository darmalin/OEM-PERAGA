import { ApiError } from "@ems/api";

export const params = (workspace_id: string) => ({ path: { workspace_id } });

export function ActionError({ error }: { error: unknown }) {
  if (!error) return null;
  return <p role="alert" className="text-sm text-required">
    {error instanceof ApiError ? Object.values(error.fields).join(" ") || error.message : "The operation failed. Try again."}
  </p>;
}

