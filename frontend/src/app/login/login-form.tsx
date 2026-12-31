"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import type { FormEvent } from "react";
import { Button, Notice } from "@/components/ui";
import { sendJson } from "@/lib/api";
import { currentUser } from "@/lib/queries";
import { safeReturnPath } from "@/lib/session";
import type { User } from "@/lib/types";

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const client = useQueryClient();
  const login = useMutation({
    mutationFn: (body: { email: string; password: string }) =>
      sendJson<User>("POST", "/auth/login", body),
    onSuccess: (user) => {
      client.clear();
      client.setQueryData(currentUser.queryKey, user);
      router.replace(safeReturnPath(params.get("next")));
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    login.mutate({ email: String(form.get("email")), password: String(form.get("password")) });
  }

  return (
    <form method="post" onSubmit={submit} className="space-y-4 border border-line bg-surface p-6">
      <h1 className="text-lg font-semibold">Sign in</h1>
      {login.isError && <Notice tone="bad">{login.error.message}</Notice>}
      <label className="block">
        <span className="mb-1 block font-medium">Email</span>
        <input
          className="control w-full"
          type="email"
          name="email"
          autoComplete="username"
          autoFocus
          required
        />
      </label>
      <label className="block">
        <span className="mb-1 block font-medium">Password</span>
        <input
          className="control w-full"
          type="password"
          name="password"
          autoComplete="current-password"
          maxLength={256}
          required
        />
      </label>
      <Button type="submit" kind="primary" className="w-full" disabled={login.isPending}>
        {login.isPending ? "Signing in" : "Sign in"}
      </Button>
    </form>
  );
}
