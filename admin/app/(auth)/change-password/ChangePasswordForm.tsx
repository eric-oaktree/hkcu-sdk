"use client";
import { useActionState } from "react";
import { useFormStatus } from "react-dom";
import { changePassword } from "@/lib/actions/auth";

function SubmitButton() {
  const { pending } = useFormStatus();
  return (
    <button
      type="submit"
      disabled={pending}
      className="w-full py-2 px-4 bg-mauve text-base rounded-lg font-medium hover:opacity-90 disabled:opacity-50 transition-opacity"
    >
      {pending ? "Updating…" : "Update password"}
    </button>
  );
}

export default function ChangePasswordForm({ userId }: { userId: number }) {
  const action = changePassword.bind(null, userId);
  const [state, formAction] = useActionState(action, undefined);
  return (
    <form action={formAction} className="space-y-4">
      {state?.error && (
        <p className="text-red text-sm bg-red/10 rounded-lg px-3 py-2">
          {state.error}
        </p>
      )}
      <div>
        <label className="block text-sm text-subtext1 mb-1">Current password</label>
        <input
          name="currentPassword"
          type="password"
          required
          className="w-full bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm focus:outline-none focus:border-mauve"
        />
      </div>
      <div>
        <label className="block text-sm text-subtext1 mb-1">New password</label>
        <input
          name="newPassword"
          type="password"
          required
          minLength={8}
          className="w-full bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm focus:outline-none focus:border-mauve"
        />
      </div>
      <SubmitButton />
    </form>
  );
}
