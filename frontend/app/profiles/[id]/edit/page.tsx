"use client";

import { use } from "react";
import ProfileForm from "@/components/ProfileForm";
import { Alert, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import type { BirthProfile } from "@/types/api";

export default function EditProfilePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { ready } = useRequireAuth();
  const { data, error, loading } = useApi<BirthProfile>(`/birth-profiles/${id}`, ready);
  if (!ready || loading) return <Spinner />;
  if (error || !data) return <main className="mx-auto max-w-2xl px-4 py-8"><Alert>{error ?? "Birth profile not found"}</Alert></main>;
  return <ProfileForm initial={data} />;
}
