import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";

import {
  ApiClientError,
  fetchAssignedCases,
  fetchCaseDetail,
  fetchCaseEntities,
  fetchCaseEvidenceList,
  fetchCaseRelationships,
  fetchReadiness,
  fetchResolutionCandidates,
} from "@/api/client";
import type { CaseAuthorizationStatus } from "@/components/layout/TopHeader";
import { useWorkspaceStore } from "@/store/workspaceStore";

export function extractErrorInfo(err: unknown): {
  status: number | null;
  message: string | null;
} {
  if (!err) {
    return { status: null, message: null };
  }
  if (err instanceof ApiClientError) {
    return { status: err.status, message: err.message };
  }
  return {
    status: null,
    message: err instanceof Error ? err.message : "Unexpected API error",
  };
}

export function useCaseContext() {
  const activeCaseCode = useWorkspaceStore((s) => s.activeCaseCode);
  const clearCaseScopedState = useWorkspaceStore((s) => s.clearCaseScopedState);

  const readinessQuery = useQuery({
    queryKey: ["api-readiness"],
    queryFn: ({ signal }) => fetchReadiness(signal),
    retry: false,
    staleTime: 30_000,
  });

  const casesQuery = useQuery({
    queryKey: ["cases"],
    queryFn: ({ signal }) => fetchAssignedCases(signal),
    retry: false,
  });

  const caseDetailQuery = useQuery({
    queryKey: ["case-detail", activeCaseCode],
    queryFn: ({ signal }) => fetchCaseDetail(activeCaseCode, signal),
    retry: false,
  });

  const entitiesQuery = useQuery({
    queryKey: ["case-entities", activeCaseCode],
    queryFn: ({ signal }) => fetchCaseEntities(activeCaseCode, { limit: 200 }, signal),
    retry: false,
  });

  const caseDetailErr = extractErrorInfo(caseDetailQuery.error);
  const entitiesErr = extractErrorInfo(entitiesQuery.error);

  const deniedReason =
    (caseDetailErr.status === 403 && caseDetailErr.message) ||
    (entitiesErr.status === 403 && entitiesErr.message) ||
    null;

  const isDenied = Boolean(deniedReason);
  const isCaseAuthorized =
    !isDenied && (caseDetailQuery.isSuccess || entitiesQuery.isSuccess);

  const authorizationStatus: CaseAuthorizationStatus = isDenied
    ? "denied"
    : isCaseAuthorized
      ? "authorized"
      : "checking";

  useEffect(() => {
    if (isDenied) {
      clearCaseScopedState();
    }
  }, [isDenied, clearCaseScopedState]);

  const relationshipsQuery = useQuery({
    queryKey: ["case-relationships", activeCaseCode],
    queryFn: ({ signal }) =>
      fetchCaseRelationships(activeCaseCode, { limit: 500 }, signal),
    enabled: isCaseAuthorized,
    retry: false,
  });

  const evidenceListQuery = useQuery({
    queryKey: ["evidence-list", activeCaseCode],
    queryFn: ({ signal }) => fetchCaseEvidenceList(activeCaseCode, signal),
    enabled: isCaseAuthorized,
    retry: false,
  });

  const resolutionQuery = useQuery({
    queryKey: ["resolution-candidates", activeCaseCode],
    queryFn: ({ signal }) => fetchResolutionCandidates(activeCaseCode, signal),
    enabled: isCaseAuthorized,
    retry: false,
  });

  return {
    activeCaseCode,
    readinessQuery,
    cases: casesQuery.data ?? [],
    caseDetail: isDenied ? undefined : caseDetailQuery.data,
    caseDetailQuery,
    entities: isDenied ? [] : (entitiesQuery.data ?? []),
    entitiesQuery,
    relationships: isDenied ? [] : (relationshipsQuery.data ?? []),
    relationshipsQuery,
    evidenceList: isDenied ? [] : (evidenceListQuery.data ?? []),
    evidenceListQuery,
    resolutionCandidates: isDenied ? [] : (resolutionQuery.data ?? []),
    resolutionQuery,
    isDenied,
    deniedReason,
    isCaseAuthorized,
    authorizationStatus,
  };
}
