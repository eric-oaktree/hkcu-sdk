"use client";
import { useActionState } from "react";
import { useFormStatus } from "react-dom";
import { register } from "@/lib/actions/auth";

function SubmitButton() {
  const { pending } = useFormStatus();
  return (
    <button
      type="submit"
      disabled={pending}
      className="w-full py-2 px-4 bg-mauve text-base rounded-lg font-medium hover:opacity-90 disabled:opacity-50 transition-opacity"
    >
      {pending ? "Creating account…" : "Create account"}
    </button>
  );
}

export default function RegisterPage() {
  const [state, action] = useActionState(register, undefined);
  return (
    <div className="min-h-screen flex items-center justify-center bg-base">
      <div className="w-full max-w-sm bg-mantle border border-surface0 rounded-xl p-8">
        <h1 className="text-xl font-semibold text-text mb-1">Create account</h1>
        <p className="text-subtext0 text-sm mb-6">You need an invite code to register</p>
        <form action={action} className="space-y-4">
          {state?.error && (
            <p className="text-red text-sm bg-red/10 rounded-lg px-3 py-2">
              {state.error}
            </p>
          )}
          <div>
            <label className="block text-sm text-subtext1 mb-1">Invite code</label>
            <input
              name="inviteCode"
              type="text"
              required
              className="w-full bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm font-mono focus:outline-none focus:border-mauve"
            />
          </div>
          <div>
            <label className="block text-sm text-subtext1 mb-1">Username</label>
            <input
              name="username"
              type="text"
              autoComplete="username"
              required
              className="w-full bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm focus:outline-none focus:border-mauve"
            />
          </div>
          <div>
            <label className="block text-sm text-subtext1 mb-1">Password</label>
            <input
              name="password"
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              className="w-full bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm focus:outline-none focus:border-mauve"
            />
          </div>
          <SubmitButton />
        </form>
        <p className="text-center text-subtext0 text-sm mt-4">
          Already have an account?{" "}
          <a href="/login" className="text-mauve hover:underline">
            Sign in
          </a>
        </p>
      </div>
    </div>
  );
}
