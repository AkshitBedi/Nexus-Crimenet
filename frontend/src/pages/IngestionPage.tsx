import { type ChangeEvent, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  FileCode2,
  FilePlus2,
  FileUp,
  Info,
  Send,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { Link, useOutletContext } from "react-router-dom";

import { ApiClientError, ingestSyntheticRecords } from "@/api/client";
import type { WorkspaceOutletContext } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { MetadataGrid } from "@/components/ui/metadata-row";
import { PageHeader } from "@/components/ui/page-header";
import { SectionHeading } from "@/components/ui/section-heading";
import { Select } from "@/components/ui/select";
import {
  buildSyntheticTemplate,
  type FieldValidationError,
  parseBackendValidationDetails,
  parseUploadedIngestionJson,
  validateIngestionBatch,
  validateSingleRecord,
} from "@/lib/ingestionValidation";
import { useAuthStore } from "@/store/authStore";
import { useWorkspaceStore } from "@/store/workspaceStore";
import type {
  IngestionBatchResponse,
  IngestionRecordResultSchema,
  IngestionSourceType,
  SyntheticIngestionRecordInput,
} from "@/types/api";

export function IngestionPage() {
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const { activeCaseCode, evidenceList } = useOutletContext<WorkspaceOutletContext>();
  const selectEvidence = useWorkspaceStore((s) => s.selectEvidence);

  const [batchLabel, setBatchLabel] = useState("synthetic-ui-batch-01");
  const [sourceName, setSourceName] = useState("synthetic_investigator_upload");
  const [inputMode, setInputMode] = useState<"manual" | "json">("manual");
  const [recordType, setRecordType] = useState<IngestionSourceType>("FIR");
  const [draftRecord, setDraftRecord] = useState<SyntheticIngestionRecordInput>(() =>
    buildSyntheticTemplate("FIR"),
  );
  const [jsonText, setJsonText] = useState<string>(() =>
    JSON.stringify(
      {
        batch_label: "synthetic-json-batch-01",
        source_name: "synthetic_json_feed",
        records: [buildSyntheticTemplate("CDR")],
      },
      null,
      2,
    ),
  );
  const [jsonError, setJsonError] = useState<string | null>(null);
  const [stagedRecords, setStagedRecords] = useState<SyntheticIngestionRecordInput[]>([]);
  const [skipClientBlock, setSkipClientBlock] = useState(false);

  const [clientErrors, setClientErrors] = useState<FieldValidationError[]>([]);
  const [backendRejection, setBackendRejection] = useState<{
    status: number;
    code: string;
    message: string;
    fieldErrors: FieldValidationError[];
  } | null>(null);
  const [lastSubmittedCount, setLastSubmittedCount] = useState<number>(0);
  const [batchResult, setBatchResult] = useState<IngestionBatchResponse | null>(null);

  const existingEvidenceCodes = useMemo(
    () => new Set(evidenceList.map((e) => e.evidence_code)),
    [evidenceList],
  );

  const liveBatchErrors = useMemo(
    () =>
      validateIngestionBatch({
        batch_label: batchLabel,
        source_name: sourceName,
        records: stagedRecords,
      }),
    [batchLabel, sourceName, stagedRecords],
  );

  const ingestMutation = useMutation({
    mutationFn: (payload: {
      caseCode: string;
      body: {
        batch_label: string;
        source_name: string;
        records: SyntheticIngestionRecordInput[];
      };
    }) => ingestSyntheticRecords(payload.caseCode, payload.body),
    onSuccess: (response) => {
      setBackendRejection(null);
      setClientErrors([]);
      setBatchResult(response);
      void queryClient.invalidateQueries({ queryKey: ["case-entities", activeCaseCode] });
      void queryClient.invalidateQueries({ queryKey: ["case-relationships", activeCaseCode] });
      void queryClient.invalidateQueries({ queryKey: ["evidence-list", activeCaseCode] });
      void queryClient.invalidateQueries({
        queryKey: ["resolution-candidates", activeCaseCode],
      });
      void queryClient.invalidateQueries({ queryKey: ["case-graph", activeCaseCode] });
      void queryClient.invalidateQueries({ queryKey: ["overview-graph", activeCaseCode] });
    },
    onError: (err: unknown) => {
      setBatchResult(null);
      if (err instanceof ApiClientError) {
        setBackendRejection({
          status: err.status,
          code: err.code,
          message: err.message,
          fieldErrors: parseBackendValidationDetails(err.details),
        });
      } else {
        setBackendRejection({
          status: 500,
          code: "REQUEST_FAILED",
          message: err instanceof Error ? err.message : "Failed to submit ingestion batch.",
          fieldErrors: [],
        });
      }
    },
  });

  function handleRecordTypeChange(nextType: IngestionSourceType) {
    setRecordType(nextType);
    setDraftRecord(buildSyntheticTemplate(nextType));
  }

  function handleAddManualRecord() {
    const errors = validateSingleRecord(draftRecord, stagedRecords.length);
    if (errors.length > 0 && !skipClientBlock) {
      setClientErrors(errors);
      return;
    }
    setClientErrors([]);
    setStagedRecords((prev) => [...prev, draftRecord]);
    setBackendRejection(null);
  }

  function handleJsonFileUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const content = typeof reader.result === "string" ? reader.result : "";
      setJsonText(content);
      setJsonError(null);
    };
    reader.readAsText(file);
  }

  function handleParseAndStageJson() {
    const parsed = parseUploadedIngestionJson(jsonText);
    if (parsed.parseError) {
      setJsonError(parsed.parseError);
      return;
    }
    setJsonError(null);
    if (parsed.batchLabel) setBatchLabel(parsed.batchLabel);
    if (parsed.sourceName) setSourceName(parsed.sourceName);
    setStagedRecords(parsed.records);
    setClientErrors([]);
    setBackendRejection(null);
  }

  function handleSubmitBatch() {
    setBackendRejection(null);
    const payload = {
      batch_label: batchLabel.trim(),
      source_name: sourceName.trim(),
      records: stagedRecords,
    };

    if (!skipClientBlock) {
      const errs = validateIngestionBatch(payload);
      if (errs.length > 0) {
        setClientErrors(errs);
        setBatchResult(null);
        return;
      }
    }

    setClientErrors([]);
    setLastSubmittedCount(stagedRecords.length);
    ingestMutation.mutate({ caseCode: activeCaseCode, body: payload });
  }

  function updateDraftField(field: string, value: string | number | null) {
    setDraftRecord((prev) => ({
      ...prev,
      [field]: value,
    }) as SyntheticIngestionRecordInput);
  }

  const draftErrors = useMemo(
    () => validateSingleRecord(draftRecord, 0),
    [draftRecord],
  );

  const resultColumns: DataTableColumn<IngestionRecordResultSchema>[] = [
    {
      key: "id",
      header: "External ID",
      render: (r) => (
        <div>
          <div className="font-mono font-semibold text-foreground">
            {r.external_record_id}
          </div>
          <div className="font-mono text-[10px] text-foreground-secondary">
            Blk #{r.provenance_block_index} · +{r.entities_created} ent · +
            {r.relationships_created} rel
          </div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (r) => (
        <Badge variant={r.status === "INGESTED" ? "verified" : "caution"}>
          {r.status}
        </Badge>
      ),
    },
    {
      key: "evidence",
      header: "Evidence Link",
      align: "right",
      render: (r) => (
        <Link
          to="/workspace/evidence"
          onClick={() => selectEvidence(r.evidence_code)}
          className="font-mono text-[11px] font-medium text-verified-foreground hover:underline"
        >
          {r.evidence_code} →
        </Link>
      ),
    },
  ];

  const pipelineSteps = [
    { num: "01", label: "Source Selection", active: true },
    { num: "02", label: "Entry / JSON", active: true },
    { num: "03", label: "Validation", active: stagedRecords.length > 0 || liveBatchErrors.length > 0 },
    { num: "04", label: "Preview", active: stagedRecords.length > 0 },
    { num: "05", label: "Results", active: Boolean(batchResult || backendRejection) },
  ];

  return (
    <div className="editorial-page">
      <PageHeader
        kicker={`Case ${activeCaseCode} · Structured Intake Pipeline`}
        title="Synthetic Multi-Source Data Ingestion"
        description={`Stage, validate, preview, and ingest synthetic FIR, CDR, UPI, and VEHICLE_ANPR payloads under ${user?.role ?? "assigned"} RBAC with SHA-256 provenance anchoring.`}
        badges={<Badge variant="caution">Synthetic Records Only</Badge>}
      />

      {/* Pipeline Progress Strip */}
      <nav
        aria-label="Ingestion Pipeline Stages"
        className="grid grid-cols-2 gap-2 sm:grid-cols-5"
      >
        {pipelineSteps.map((step) => (
          <div
            key={step.num}
            className={`rounded-md border px-3 py-2 text-xs ${
              step.active
                ? "border-accent bg-surface font-medium text-foreground"
                : "border-border bg-surface-secondary/50 text-foreground-secondary"
            }`}
          >
            <span className="font-mono text-[10px] text-foreground-secondary">
              {step.num} ·{" "}
            </span>
            <span>{step.label}</span>
          </div>
        ))}
      </nav>

      <Alert variant="info" className="flex items-start gap-2">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
        <p className="text-[11px] text-foreground-secondary">
          Target case <strong className="font-mono text-foreground">{activeCaseCode}</strong>
          . Backend enforces Pydantic field validation, case assignment checks, idempotent
          replays for matching payloads, and atomic transaction rollback on HTTP 409 conflict.
        </p>
      </Alert>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
        {/* Left: Prepare & Validate Source Records */}
        <section className="editorial-panel space-y-4 p-4 text-xs">
          <SectionHeading
            title="1. Prepare Synthetic Ingestion Batch"
            meta={
              <div className="flex items-center gap-1">
                <Button
                  type="button"
                  size="sm"
                  variant={inputMode === "manual" ? "default" : "outline"}
                  onClick={() => setInputMode("manual")}
                >
                  <FilePlus2 className="h-3.5 w-3.5" />
                  Manual Entry
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant={inputMode === "json" ? "default" : "outline"}
                  onClick={() => setInputMode("json")}
                >
                  <FileCode2 className="h-3.5 w-3.5" />
                  JSON Upload / Editor
                </Button>
              </div>
            }
          />

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="ingest-batch-label"
                className="mb-1 block text-[11px] font-medium text-foreground-secondary"
              >
                Batch Label
              </label>
              <Input
                id="ingest-batch-label"
                aria-label="Batch Label"
                value={batchLabel}
                onChange={(e) => setBatchLabel(e.target.value)}
              />
            </div>
            <div>
              <label
                htmlFor="ingest-source-name"
                className="mb-1 block text-[11px] font-medium text-foreground-secondary"
              >
                Source Feed Name
              </label>
              <Input
                id="ingest-source-name"
                aria-label="Source Feed Name"
                value={sourceName}
                onChange={(e) => setSourceName(e.target.value)}
              />
            </div>
          </div>

          {inputMode === "manual" ? (
            <div className="editorial-inset space-y-3 p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <label
                    htmlFor="ingest-record-type"
                    className="text-[11px] font-medium text-foreground-secondary"
                  >
                    Record Type
                  </label>
                  <Select
                    id="ingest-record-type"
                    aria-label="Ingestion Record Type"
                    value={recordType}
                    onChange={(e) =>
                      handleRecordTypeChange(e.target.value as IngestionSourceType)
                    }
                    className="w-44"
                  >
                    <option value="FIR">FIR</option>
                    <option value="CDR">CDR</option>
                    <option value="UPI">UPI</option>
                    <option value="VEHICLE_ANPR">VEHICLE_ANPR</option>
                  </Select>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => setDraftRecord(buildSyntheticTemplate(recordType))}
                >
                  Load Sample Template
                </Button>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-3">
                <div>
                  <label
                    htmlFor="rec-ext-id"
                    className="mb-1 block text-[11px] text-foreground-secondary"
                  >
                    External Record ID *
                  </label>
                  <Input
                    id="rec-ext-id"
                    aria-label="External Record ID"
                    value={draftRecord.external_record_id}
                    onChange={(e) =>
                      updateDraftField("external_record_id", e.target.value)
                    }
                  />
                </div>
                <div>
                  <label
                    htmlFor="rec-agency"
                    className="mb-1 block text-[11px] text-foreground-secondary"
                  >
                    Source Agency *
                  </label>
                  <Input
                    id="rec-agency"
                    aria-label="Source Agency"
                    value={draftRecord.source_agency}
                    onChange={(e) => updateDraftField("source_agency", e.target.value)}
                  />
                </div>
                <div>
                  <label
                    htmlFor="rec-occurred"
                    className="mb-1 block text-[11px] text-foreground-secondary"
                  >
                    Occurred At (ISO UTC) *
                  </label>
                  <Input
                    id="rec-occurred"
                    aria-label="Occurred At"
                    value={draftRecord.occurred_at}
                    onChange={(e) => updateDraftField("occurred_at", e.target.value)}
                  />
                </div>
              </div>

              {draftRecord.source_type === "FIR" && (
                <div className="grid gap-2.5 sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <label
                      htmlFor="fir-title"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      FIR Title *
                    </label>
                    <Input
                      id="fir-title"
                      aria-label="FIR Title"
                      value={draftRecord.title}
                      onChange={(e) => updateDraftField("title", e.target.value)}
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label
                      htmlFor="fir-narrative"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Narrative (min 10 chars) *
                    </label>
                    <textarea
                      id="fir-narrative"
                      aria-label="FIR Narrative"
                      rows={2}
                      value={draftRecord.narrative}
                      onChange={(e) => updateDraftField("narrative", e.target.value)}
                      className="w-full rounded-md border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="fir-suspect"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Suspect Name *
                    </label>
                    <Input
                      id="fir-suspect"
                      aria-label="Suspect Name"
                      value={draftRecord.suspect_name}
                      onChange={(e) => updateDraftField("suspect_name", e.target.value)}
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="fir-phone"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Phone Number
                    </label>
                    <Input
                      id="fir-phone"
                      aria-label="FIR Phone Number"
                      value={draftRecord.phone_number ?? ""}
                      onChange={(e) =>
                        updateDraftField("phone_number", e.target.value || null)
                      }
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="fir-veh"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Vehicle Registration
                    </label>
                    <Input
                      id="fir-veh"
                      aria-label="FIR Vehicle Registration"
                      value={draftRecord.vehicle_reg ?? ""}
                      onChange={(e) =>
                        updateDraftField("vehicle_reg", e.target.value || null)
                      }
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="fir-loc"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Location Name
                    </label>
                    <Input
                      id="fir-loc"
                      aria-label="FIR Location"
                      value={draftRecord.location_name ?? ""}
                      onChange={(e) =>
                        updateDraftField("location_name", e.target.value || null)
                      }
                    />
                  </div>
                </div>
              )}

              {draftRecord.source_type === "CDR" && (
                <div className="grid gap-2.5 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="cdr-caller"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Caller Phone *
                    </label>
                    <Input
                      id="cdr-caller"
                      aria-label="Caller Phone"
                      value={draftRecord.caller_phone}
                      onChange={(e) => updateDraftField("caller_phone", e.target.value)}
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="cdr-receiver"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Receiver Phone *
                    </label>
                    <Input
                      id="cdr-receiver"
                      aria-label="Receiver Phone"
                      value={draftRecord.receiver_phone}
                      onChange={(e) =>
                        updateDraftField("receiver_phone", e.target.value)
                      }
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="cdr-duration"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Duration (seconds) *
                    </label>
                    <Input
                      id="cdr-duration"
                      type="number"
                      aria-label="Duration Seconds"
                      value={draftRecord.duration_sec}
                      onChange={(e) =>
                        updateDraftField("duration_sec", Number(e.target.value))
                      }
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="cdr-tower"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Cell Tower
                    </label>
                    <Input
                      id="cdr-tower"
                      aria-label="Cell Tower"
                      value={draftRecord.cell_tower ?? ""}
                      onChange={(e) =>
                        updateDraftField("cell_tower", e.target.value || null)
                      }
                    />
                  </div>
                </div>
              )}

              {draftRecord.source_type === "UPI" && (
                <div className="grid gap-2.5 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="upi-sender"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Sender VPA *
                    </label>
                    <Input
                      id="upi-sender"
                      aria-label="Sender VPA"
                      value={draftRecord.sender_vpa}
                      onChange={(e) => updateDraftField("sender_vpa", e.target.value)}
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="upi-receiver"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Receiver VPA *
                    </label>
                    <Input
                      id="upi-receiver"
                      aria-label="Receiver VPA"
                      value={draftRecord.receiver_vpa}
                      onChange={(e) => updateDraftField("receiver_vpa", e.target.value)}
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="upi-amount"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Amount (INR) *
                    </label>
                    <Input
                      id="upi-amount"
                      type="number"
                      aria-label="Amount INR"
                      value={draftRecord.amount_inr}
                      onChange={(e) =>
                        updateDraftField("amount_inr", Number(e.target.value))
                      }
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="upi-ref"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Reference No *
                    </label>
                    <Input
                      id="upi-ref"
                      aria-label="UPI Reference No"
                      value={draftRecord.reference_no}
                      onChange={(e) => updateDraftField("reference_no", e.target.value)}
                    />
                  </div>
                </div>
              )}

              {draftRecord.source_type === "VEHICLE_ANPR" && (
                <div className="grid gap-2.5 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="anpr-plate"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Vehicle Registration *
                    </label>
                    <Input
                      id="anpr-plate"
                      aria-label="Vehicle Registration"
                      value={draftRecord.vehicle_reg}
                      onChange={(e) => updateDraftField("vehicle_reg", e.target.value)}
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="anpr-toll"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Toll Location *
                    </label>
                    <Input
                      id="anpr-toll"
                      aria-label="Toll Location"
                      value={draftRecord.toll_location}
                      onChange={(e) => updateDraftField("toll_location", e.target.value)}
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="anpr-driver"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Driver Name
                    </label>
                    <Input
                      id="anpr-driver"
                      aria-label="Driver Name"
                      value={draftRecord.driver_name ?? ""}
                      onChange={(e) =>
                        updateDraftField("driver_name", e.target.value || null)
                      }
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="anpr-speed"
                      className="mb-1 block text-[11px] text-foreground-secondary"
                    >
                      Speed (km/h)
                    </label>
                    <Input
                      id="anpr-speed"
                      type="number"
                      aria-label="Speed km/h"
                      value={draftRecord.speed_kmh ?? ""}
                      onChange={(e) =>
                        updateDraftField(
                          "speed_kmh",
                          e.target.value ? Number(e.target.value) : null,
                        )
                      }
                    />
                  </div>
                </div>
              )}

              {draftErrors.length > 0 && (
                <Alert variant="caution" className="space-y-1 text-[11px]">
                  <div className="font-semibold">
                    Client Pre-Submission Check ({draftErrors.length} issue(s))
                  </div>
                  {draftErrors.map((err, idx) => (
                    <div key={idx}>
                      <code className="font-mono font-semibold">{err.field}</code>:{" "}
                      {err.message}
                    </div>
                  ))}
                </Alert>
              )}

              <Button
                type="button"
                variant="secondary"
                className="w-full"
                onClick={handleAddManualRecord}
              >
                <FilePlus2 className="h-3.5 w-3.5" />
                Add {draftRecord.source_type} Record to Batch
              </Button>
            </div>
          ) : (
            <div className="editorial-inset space-y-2.5 p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-border-strong bg-surface px-2.5 py-1.5 text-[11px] font-medium hover:bg-surface-secondary">
                  <FileUp className="h-3.5 w-3.5 text-accent" />
                  <span>Upload JSON File</span>
                  <input
                    type="file"
                    aria-label="Upload JSON File"
                    accept=".json,application/json"
                    onChange={handleJsonFileUpload}
                    className="sr-only"
                  />
                </label>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setJsonText(
                      JSON.stringify(
                        {
                          batch_label: "synthetic-multi-sample-01",
                          source_name: "synthetic_multi_agency_feed",
                          records: [
                            buildSyntheticTemplate("FIR"),
                            buildSyntheticTemplate("CDR"),
                            buildSyntheticTemplate("UPI"),
                            buildSyntheticTemplate("VEHICLE_ANPR"),
                          ],
                        },
                        null,
                        2,
                      ),
                    );
                    setJsonError(null);
                  }}
                >
                  Load All 4 Synthetic Samples
                </Button>
              </div>

              <textarea
                aria-label="Ingestion JSON Payload"
                rows={12}
                value={jsonText}
                onChange={(e) => setJsonText(e.target.value)}
                className="w-full rounded-md border border-border-strong bg-surface p-2.5 font-mono text-[11px] text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              />

              {jsonError && <Alert variant="danger">{jsonError}</Alert>}

              <Button
                type="button"
                variant="secondary"
                className="w-full"
                onClick={handleParseAndStageJson}
              >
                Parse &amp; Stage JSON Batch
              </Button>
            </div>
          )}
        </section>

        {/* Right: Validation Preview, Submission & Results */}
        <div className="space-y-5">
          <section className="editorial-panel space-y-3 p-4 text-xs">
            <SectionHeading
              title={`2. Staged Batch Preview (${stagedRecords.length})`}
              meta={
                stagedRecords.length > 0 && (
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setStagedRecords([]);
                      setClientErrors([]);
                      setBackendRejection(null);
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Clear
                  </Button>
                )
              }
            />

            {stagedRecords.length === 0 ? (
              <EmptyState
                title="No Records Staged Yet"
                description="Add records from Manual Entry or parse a JSON payload on the left."
              />
            ) : (
              <div className="max-h-60 space-y-2 overflow-y-auto pr-1">
                {stagedRecords.map((rec, idx) => {
                  const rowErrors = liveBatchErrors.filter(
                    (e) => e.recordIndex === idx,
                  );
                  const matchesPersisted = existingEvidenceCodes.has(
                    rec.external_record_id.trim(),
                  );
                  return (
                    <div
                      key={`${rec.external_record_id}-${idx}`}
                      className={`space-y-1 rounded-md border p-2.5 text-[11px] ${
                        rowErrors.length > 0
                          ? "border-warning/45 bg-warning-soft"
                          : "border-border bg-surface-secondary/50"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <Badge variant="info">{rec.source_type}</Badge>
                          <span className="font-mono font-semibold text-foreground">
                            {rec.external_record_id}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5">
                          {rowErrors.length > 0 ? (
                            <Badge variant="caution">
                              {rowErrors.length} error(s)
                            </Badge>
                          ) : (
                            <Badge variant="verified">Valid</Badge>
                          )}
                          <button
                            type="button"
                            aria-label={`Remove record ${idx + 1}`}
                            onClick={() =>
                              setStagedRecords((prev) =>
                                prev.filter((_, i) => i !== idx),
                              )
                            }
                            className="text-foreground-secondary hover:text-danger"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                      <div className="text-foreground-secondary">
                        {rec.source_agency} ·{" "}
                        {new Date(rec.occurred_at).toLocaleString()}
                      </div>
                      {matchesPersisted && (
                        <div className="text-[10px] text-warning-foreground">
                          Matches existing case evidence `{rec.external_record_id}`:
                          identical payload replays idempotently; modified payload
                          returns HTTP 409 Conflict.
                        </div>
                      )}
                      {rowErrors.map((err, eIdx) => (
                        <div key={eIdx} className="text-[10px] text-warning-foreground">
                          • <code>{err.field}</code>: {err.message}
                        </div>
                      ))}
                    </div>
                  );
                })}
              </div>
            )}

            {clientErrors.length > 0 && (
              <Alert variant="caution" className="space-y-1 text-[11px]">
                <div className="font-semibold">
                  Client-Side Validation Blocked Submission ({clientErrors.length}{" "}
                  issue(s))
                </div>
                {clientErrors.map((err, i) => (
                  <div key={i}>
                    {err.recordIndex !== null ? `Record #${err.recordIndex + 1} · ` : ""}
                    <code>{err.field}</code>: {err.message}
                  </div>
                ))}
              </Alert>
            )}

            <label className="flex items-center gap-2 text-[11px] text-foreground-secondary">
              <input
                type="checkbox"
                checked={skipClientBlock}
                onChange={(e) => setSkipClientBlock(e.target.checked)}
                className="h-3.5 w-3.5 accent-[#B57E37]"
              />
              <span>
                Bypass client-side block to inspect server Pydantic / conflict validation
              </span>
            </label>

            <Button
              type="button"
              className="w-full"
              disabled={stagedRecords.length === 0 || ingestMutation.isPending}
              onClick={handleSubmitBatch}
            >
              <Send className="h-3.5 w-3.5" />
              {ingestMutation.isPending
                ? "Ingesting Batch & Anchoring Provenance…"
                : `Submit ${stagedRecords.length} Record(s) to ${activeCaseCode}`}
            </Button>
          </section>

          {backendRejection && (
            <Alert variant="danger" className="space-y-1.5 text-xs">
              <div className="flex items-center gap-2 font-semibold">
                <ShieldAlert className="h-4 w-4 text-danger" />
                Backend Rejected ({backendRejection.status} · {backendRejection.code})
              </div>
              <p>{backendRejection.message}</p>
              {backendRejection.status === 409 && (
                <p className="text-[11px]">
                  Atomic transaction rolled back cleanly; zero partial records were
                  persisted from this batch.
                </p>
              )}
              {backendRejection.fieldErrors.length > 0 && (
                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px]">
                  {backendRejection.fieldErrors.map((fe, idx) => (
                    <li key={idx}>
                      {fe.recordIndex !== null ? `Record #${fe.recordIndex + 1} · ` : ""}
                      <code>{fe.field}</code>: {fe.message}
                    </li>
                  ))}
                </ul>
              )}
            </Alert>
          )}

          {batchResult && (
            <section className="editorial-panel space-y-3 p-4 text-xs">
              <SectionHeading
                title="3. Ingestion Batch Summary"
                icon={<CheckCircle2 className="h-3.5 w-3.5 text-verified" />}
                meta={<Badge variant="verified">{batchResult.case_code}</Badge>}
              />
              <MetadataGrid
                columns={4}
                items={[
                  { label: "Submitted", value: String(lastSubmittedCount), mono: true },
                  {
                    label: "Ingested",
                    value: String(batchResult.ingested_count),
                    mono: true,
                  },
                  {
                    label: "Replays",
                    value: String(batchResult.idempotent_replay_count),
                    mono: true,
                  },
                  { label: "Rejected", value: "0", mono: true },
                ]}
              />
              <div className="flex flex-wrap gap-3 font-mono text-[11px] text-foreground-secondary">
                <span>Entities created: {batchResult.entities_created}</span>
                <span>·</span>
                <span>Relationships created: {batchResult.relationships_created}</span>
                <span>·</span>
                <span className="text-warning-foreground">
                  Candidates flagged: {batchResult.resolution_candidates_flagged}
                </span>
              </div>
              <DataTable
                columns={resultColumns}
                rows={batchResult.results}
                rowKey={(r) => `${r.external_record_id}-${r.provenance_block_index}`}
                maxHeightClassName="max-h-56"
              />
            </section>
          )}

          <div className="editorial-inset flex items-start gap-2 px-3 py-2 text-[11px] text-foreground-secondary">
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              Batch history note: The backend API exposes transactional batch submission (
              <code>POST /ingestion/records</code>) without a batch-history list endpoint.
              View persisted evidence ingestion timestamps in Case Overview or Evidence
              Intel.
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
