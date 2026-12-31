import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <main className="mx-auto max-w-sm px-4 pt-[18vh]">
      <Suspense>
        <LoginForm />
      </Suspense>
    </main>
  );
}
