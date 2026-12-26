import Link from "next/link";
import { LogIn } from "lucide-react";

/** Shown on pages that hold a person's own work (Library, History) when nobody is signed in. */
export function SignInNotice({ title, text }: { title: string; text: string }) {
  return (
    <div
      data-testid="signin-notice"
      className="max-w-xl mx-auto mt-10 p-8 rounded-2xl bg-slate-900/60 border border-crimson-500/30 text-center space-y-4"
    >
      <LogIn className="h-8 w-8 text-crimson-400 mx-auto" />
      <h2 className="text-xl font-bold text-white">{title}</h2>
      <p className="text-sm text-slate-400">{text}</p>
      <div className="flex flex-wrap justify-center gap-3 pt-2">
        <Link href="/login" className="px-4 py-2 rounded-lg bg-crimson-600 hover:bg-crimson-700 text-white text-sm font-medium">
          Sign in
        </Link>
        <Link
          href="/login?mode=signup"
          className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-sm"
        >
          Create free account
        </Link>
        <Link href="/convert" className="px-4 py-2 rounded-lg text-slate-400 hover:text-white text-sm">
          Try a conversion first
        </Link>
      </div>
    </div>
  );
}
