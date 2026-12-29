"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { ApiClient, ApiError, describeError, type LectureData } from "@/services/apiClient";
import { LectureView } from "@/components/study/LectureView";
import { SignInNotice } from "@/components/auth/SignInNotice";

export default function LecturePage() {
  const { id } = useParams<{ id: string }>();
  const [lecture, setLecture] = useState<LectureData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [signedOut, setSignedOut] = useState(false);

  useEffect(() => {
    const load = id === "sample" ? ApiClient.studySample() : ApiClient.getLecture(id);
    load.then(setLecture).catch((err) => {
      if (err instanceof ApiError && err.status === 401) setSignedOut(true);
      else setError(describeError(err));
    });
  }, [id]);

  if (signedOut) {
    return (
      <div className="p-4 sm:p-8">
        <SignInNotice title="Sign in to see these notes" text="Lecture notes are private to the account that made them." />
      </div>
    );
  }
  if (error) return <p className="p-8 text-rose-300">{error}</p>;
  if (!lecture) {
    return (
      <div className="p-8 flex items-center gap-2 text-slate-400">
        <Loader2 className="h-5 w-5 animate-spin" /> Loading the lecture…
      </div>
    );
  }
  return <LectureView initial={lecture} />;
}
