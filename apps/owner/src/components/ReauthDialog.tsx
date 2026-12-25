"use client";

import * as React from "react";
import { ApiError, apiFetch } from "@royal-gym/shared-types";
import { Button, Dialog, Field, InlineAlert, Input } from "@royal-gym/ui";

export function ReauthDialog({
  open,
  onClose,
  onSuccess,
  reason = "This sensitive operation requires recent password and authenticator verification.",
}: {
  open: boolean;
  onClose: () => void;
  onSuccess: () => void;
  reason?: string;
}) {
  const [password, setPassword] = React.useState("");
  const [code, setCode] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await apiFetch("/auth/owner/reauth", {
        method: "POST",
        audience: "OWNER",
        body: { password, code },
      });
      setPassword("");
      setCode("");
      onSuccess();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Verification failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} title="Confirm identity" description={reason}>
      <form onSubmit={submit} className="space-y-4">
        {error ? <InlineAlert tone="danger">{error}</InlineAlert> : null}
        <Field label="Password" htmlFor="reauth-password" required>
          <Input
            id="reauth-password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </Field>
        <Field label="6-digit authenticator code" htmlFor="reauth-code" required>
          <Input
            id="reauth-code"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            className="rg-mono"
            required
          />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={loading}>
            Verify &amp; continue
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
