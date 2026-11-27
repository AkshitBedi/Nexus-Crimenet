import { useState } from "react";
import { CheckCircle2, FileLock2, ShieldAlert, ShieldCheck } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import type { EvidenceRecordRead, EvidenceVerificationResponse } from "@/types/api";

interface ProvenancePanelProps {
  evidenceList: EvidenceRecordRead[];
  selectedEvidenceCode: string | null;
  evidenceDetail: EvidenceRecordRead | undefined;
  verification: EvidenceVerificationResponse | undefined;
  verifying: boolean;
  verificationError: string | null;
  onSelectEvidence: (evidenceCode: string) => void;
  onVerify: (evidenceCode: string, simulateTamper: boolean) => void;
}

export function ProvenancePanel({
  evidenceList,
  selectedEvidenceCode,
  evidenceDetail,
  verification,
  verifying,
  verificationError,
  onSelectEvidence,
  onVerify,
}: ProvenancePanelProps) {
  const [simulateTamper, setSimulateTamper] = useState(false);

  const activeCode =
    selectedEvidenceCode ?? evidenceList[0]?.evidence_code ?? "";
  const displayedRecord =
    evidenceDetail ??
    evidenceList.find((e) => e.evidence_code === activeCode) ??
    evidenceList[0];

  return (
    <div className="space-y-3 text-xs">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 font-semibold text-foreground">
          <FileLock2 className="h-3.5 w-3.5 text-accent" />
          Cryptographic Provenance
        </span>
        <Badge variant="muted">SHA-256 Chain</Badge>
      </div>

      {evidenceList.length === 0 ? (
        <div className="rounded-md border border-dashed border-border-strong p-4 text-center text-foreground-secondary">
          No evidence records persisted for this case.
        </div>
      ) : (
        <>
          <div className="editorial-inset space-y-2.5 p-3">
            <label
              htmlFor="provenance-evidence-select"
              className="block text-[11px] font-medium text-foreground-secondary"
            >
              Inspect Evidence Record
            </label>
            <Select
              id="provenance-evidence-select"
              aria-label="Evidence Record Selector"
              value={activeCode}
              onChange={(e) => onSelectEvidence(e.target.value)}
            >
              {evidenceList.map((ev) => (
                <option key={ev.id} value={ev.evidence_code}>
                  {ev.evidence_code} — {ev.source_type} ({ev.source_agency})
                </option>
              ))}
            </Select>

            {displayedRecord && (
              <div className="space-y-1.5 rounded-sm border border-border bg-surface p-2.5 text-[11px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-foreground">
                    {displayedRecord.evidence_code}
                  </span>
                  <Badge variant="muted">{displayedRecord.source_type}</Badge>
                </div>
                <div className="text-foreground-secondary">
                  Agency: {displayedRecord.source_agency} ·{" "}
                  {new Date(displayedRecord.occurred_at).toLocaleString()}
                </div>
                <div className="break-all font-mono text-[10px] text-foreground-secondary">
                  SHA-256: {displayedRecord.canonical_sha256}
                </div>
                <pre className="max-h-28 overflow-auto rounded-sm border border-border bg-surface-secondary p-2 font-mono text-[10px] text-foreground">
                  {JSON.stringify(displayedRecord.raw_payload, null, 2)}
                </pre>
              </div>
            )}

            <label className="flex items-center gap-2 rounded-sm border border-border bg-surface px-2.5 py-1.5 text-[11px] text-foreground-secondary">
              <input
                type="checkbox"
                checked={simulateTamper}
                onChange={(e) => setSimulateTamper(e.target.checked)}
                className="h-3.5 w-3.5 accent-[#B57E37]"
              />
              <span>
                Non-destructive tamper simulation check (<code>simulate_tamper</code>)
              </span>
            </label>

            <Button
              type="button"
              className="w-full"
              disabled={!activeCode || verifying}
              onClick={() => onVerify(activeCode, simulateTamper)}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              {verifying
                ? "Verifying Hash Chain…"
                : simulateTamper
                  ? "Verify Provenance (Simulate Tamper)"
                  : "Verify Hash & Chain"}
            </Button>
          </div>

          {verificationError && <Alert variant="danger">{verificationError}</Alert>}

          {verification && (
            <div className="editorial-inset space-y-2.5 p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-foreground">Verification Result</span>
                <Badge
                  variant={
                    verification.verified && verification.chain_verified
                      ? "verified"
                      : "danger"
                  }
                  data-testid="provenance-status-badge"
                >
                  {verification.verified && verification.chain_verified ? (
                    <CheckCircle2 className="h-3 w-3" />
                  ) : (
                    <ShieldAlert className="h-3 w-3" />
                  )}
                  {verification.status}
                </Badge>
              </div>

              {(!verification.verified || !verification.chain_verified) && (
                <Alert variant="danger" className="space-y-1">
                  <div className="font-semibold">Integrity Mismatch Detected</div>
                  {verification.issues.map((issue, idx) => (
                    <p key={idx}>
                      [{issue.issue_type}] {issue.detail}
                    </p>
                  ))}
                </Alert>
              )}

              <div className="space-y-1 rounded-sm border border-border bg-surface p-2 font-mono text-[10px]">
                <div className="text-foreground">
                  Block #{verification.block_index} · Checked{" "}
                  {verification.total_blocks_checked} chain block(s)
                </div>
                <div className="break-all text-foreground-secondary">
                  Anchored hash: {verification.anchored_record_hash}
                </div>
                <div className="break-all text-foreground-secondary">
                  Recomputed:    {verification.recomputed_payload_hash}
                </div>
                <div className="break-all text-foreground-secondary">
                  Prev block:    {verification.prev_block_hash}
                </div>
                <div className="break-all text-verified-foreground">
                  Block hash:    {verification.block_hash}
                </div>
              </div>

              <p className="text-[10px] leading-relaxed text-foreground-secondary">
                {verification.honesty_note}
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
