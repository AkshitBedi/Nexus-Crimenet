import type {
  IngestionBatchRequest,
  IngestionSourceType,
  SyntheticIngestionRecordInput,
} from "@/types/api";

const INDIAN_PHONE_RE = /^(?:\+?91|0)?([6-9]\d{9})$/;
const VEHICLE_REG_RE = /^([A-Z]{2})[\s-]?(\d{2})[\s-]?([A-Z]{1,3})[\s-]?(\d{1,4})$/;
const UPI_VPA_RE = /^([a-z0-9][a-z0-9._-]{1,63})@([a-z0-9][a-z0-9.-]{1,31})$/;
const HONORIFICS = new Set(["mr", "mrs", "ms", "shri", "smt", "dr", "insp", "si", "asi"]);

export interface FieldValidationError {
  recordIndex: number | null;
  field: string;
  message: string;
}

export function isValidIndianPhone(raw: string): boolean {
  const cleaned = raw.trim().replace(/[\s().-]+/g, "");
  return INDIAN_PHONE_RE.test(cleaned);
}

export function isValidVehicleReg(raw: string): boolean {
  const cleaned = raw.trim().toUpperCase().replace(/[\s-]+/g, "");
  return VEHICLE_REG_RE.test(cleaned);
}

export function isValidUpiVpa(raw: string): boolean {
  const cleaned = raw.trim().toLowerCase();
  return UPI_VPA_RE.test(cleaned);
}

export function isValidPersonName(raw: string): boolean {
  if (raw.trim().length < 2 || raw.trim().length > 150) return false;
  const tokens = raw.trim().split(/[\s,]+/).filter(Boolean);
  const meaningful = tokens
    .map((t) => t.replace(/[^\w]/g, ""))
    .filter((t) => t.length > 0 && !HONORIFICS.has(t.toLowerCase()));
  return meaningful.length > 0;
}

export function isValidLocation(raw: string): boolean {
  const collapsed = raw.trim().replace(/\s+/g, " ");
  if (collapsed.length < 2) return false;
  return /[a-z0-9]/i.test(collapsed);
}

export function isValidIsoTimestamp(raw: string): boolean {
  if (!raw.trim()) return false;
  const parsed = Date.parse(raw);
  return !Number.isNaN(parsed);
}

export function buildSyntheticTemplate(
  type: IngestionSourceType,
): SyntheticIngestionRecordInput {
  switch (type) {
    case "FIR":
      return {
        source_type: "FIR",
        external_record_id: "SYN-FIR-501",
        source_agency: "Synthetic Crime Branch",
        occurred_at: "2026-04-14T10:30:00Z",
        title: "Synthetic Intelligence Follow-Up FIR Note",
        narrative:
          "Synthetic witness observation placing suspect near Noida Sector 18 logistics hub.",
        suspect_name: "Mr. Arjun K Mehta",
        phone_number: "+91 98110 23451",
        vehicle_reg: "DL-01-AB-4321",
        location_name: "Sector 18, Noida",
      };
    case "CDR":
      return {
        source_type: "CDR",
        external_record_id: "SYN-CDR-502",
        source_agency: "Synthetic Telecom Gateway",
        occurred_at: "2026-04-15T16:45:00Z",
        caller_phone: "+91 98720 54999",
        receiver_phone: "+91 98230 11223",
        caller_name: "Bilal Khan",
        receiver_name: "Chandan Verma",
        duration_sec: 215,
        cell_tower: "TWR-NOIDA-04",
        location_name: "Sector 18, Noida",
      };
    case "UPI":
      return {
        source_type: "UPI",
        external_record_id: "SYN-UPI-503",
        source_agency: "Synthetic NPCI Audit",
        occurred_at: "2026-04-16T11:20:00Z",
        sender_vpa: "bk.logistics@okicici",
        receiver_vpa: "verma.traders@okicici",
        sender_name: "Bilal Khan",
        receiver_name: "Chandan Verma",
        amount_inr: 65000,
        reference_no: "NPCI-SYN-50301",
        remarks: "Synthetic logistics settlement transfer",
      };
    case "VEHICLE_ANPR":
      return {
        source_type: "VEHICLE_ANPR",
        external_record_id: "SYN-ANPR-504",
        source_agency: "Synthetic Highway ANPR",
        occurred_at: "2026-04-17T08:15:00Z",
        vehicle_reg: "DL-01-AB-4321",
        toll_location: "Cyber Hub, Gurugram",
        driver_name: "Deepak Rao",
        speed_kmh: 64.5,
      };
  }
}

export function validateSingleRecord(
  record: SyntheticIngestionRecordInput,
  index: number,
): FieldValidationError[] {
  const errors: FieldValidationError[] = [];
  const push = (field: string, message: string) =>
    errors.push({ recordIndex: index, field, message });

  if (
    !record.external_record_id ||
    record.external_record_id.trim().length < 2 ||
    record.external_record_id.trim().length > 128
  ) {
    push("external_record_id", "Must be 2 to 128 characters.");
  }
  if (
    !record.source_agency ||
    record.source_agency.trim().length < 2 ||
    record.source_agency.trim().length > 255
  ) {
    push("source_agency", "Must be 2 to 255 characters.");
  }
  if (!isValidIsoTimestamp(record.occurred_at)) {
    push("occurred_at", "Must be a valid ISO-8601 timestamp.");
  }

  switch (record.source_type) {
    case "FIR":
      if (!record.title || record.title.trim().length < 3 || record.title.trim().length > 255) {
        push("title", "Title must be 3 to 255 characters.");
      }
      if (
        !record.narrative ||
        record.narrative.trim().length < 10 ||
        record.narrative.trim().length > 5000
      ) {
        push("narrative", "Narrative must be 10 to 5000 characters.");
      }
      if (!isValidPersonName(record.suspect_name)) {
        push("suspect_name", "Suspect name must contain a non-honorific name (min 2 chars).");
      }
      if (record.phone_number && !isValidIndianPhone(record.phone_number)) {
        push("phone_number", "Must be a valid 10-digit Indian mobile number (+91/0 prefix allowed).");
      }
      if (record.vehicle_reg && !isValidVehicleReg(record.vehicle_reg)) {
        push("vehicle_reg", "Must match Indian plate format (e.g. DL-01-AB-4321).");
      }
      if (record.location_name && !isValidLocation(record.location_name)) {
        push("location_name", "Location must be at least 2 alphanumeric characters.");
      }
      break;

    case "CDR":
      if (!isValidIndianPhone(record.caller_phone)) {
        push("caller_phone", "Caller phone must be a valid Indian mobile number.");
      }
      if (!isValidIndianPhone(record.receiver_phone)) {
        push("receiver_phone", "Receiver phone must be a valid Indian mobile number.");
      }
      if (record.caller_name && !isValidPersonName(record.caller_name)) {
        push("caller_name", "Caller name must be at least 2 meaningful characters.");
      }
      if (record.receiver_name && !isValidPersonName(record.receiver_name)) {
        push("receiver_name", "Receiver name must be at least 2 meaningful characters.");
      }
      if (
        !Number.isInteger(record.duration_sec) ||
        record.duration_sec < 0 ||
        record.duration_sec > 86400
      ) {
        push("duration_sec", "Duration must be an integer between 0 and 86400 seconds.");
      }
      if (record.location_name && !isValidLocation(record.location_name)) {
        push("location_name", "Location must be at least 2 alphanumeric characters.");
      }
      break;

    case "UPI":
      if (!isValidUpiVpa(record.sender_vpa)) {
        push("sender_vpa", "Sender VPA must match local@handle format.");
      }
      if (!isValidUpiVpa(record.receiver_vpa)) {
        push("receiver_vpa", "Receiver VPA must match local@handle format.");
      }
      if (record.sender_name && !isValidPersonName(record.sender_name)) {
        push("sender_name", "Sender name must be valid.");
      }
      if (record.receiver_name && !isValidPersonName(record.receiver_name)) {
        push("receiver_name", "Receiver name must be valid.");
      }
      if (
        typeof record.amount_inr !== "number" ||
        !Number.isFinite(record.amount_inr) ||
        record.amount_inr <= 0 ||
        record.amount_inr > 100_000_000
      ) {
        push("amount_inr", "Amount must be > 0 and <= 100,000,000 INR.");
      }
      if (
        !record.reference_no ||
        record.reference_no.trim().length < 3 ||
        record.reference_no.trim().length > 128
      ) {
        push("reference_no", "Reference number must be 3 to 128 characters.");
      }
      break;

    case "VEHICLE_ANPR":
      if (!isValidVehicleReg(record.vehicle_reg)) {
        push("vehicle_reg", "Vehicle registration must match Indian plate format (e.g. DL-01-AB-4321).");
      }
      if (!isValidLocation(record.toll_location)) {
        push("toll_location", "Toll location must be at least 2 characters.");
      }
      if (record.driver_name && !isValidPersonName(record.driver_name)) {
        push("driver_name", "Driver name must be valid.");
      }
      if (
        record.speed_kmh !== undefined &&
        record.speed_kmh !== null &&
        (!Number.isFinite(record.speed_kmh) || record.speed_kmh < 0 || record.speed_kmh > 300)
      ) {
        push("speed_kmh", "Speed must be between 0 and 300 km/h.");
      }
      break;
  }

  return errors;
}

export function validateIngestionBatch(
  batch: IngestionBatchRequest,
): FieldValidationError[] {
  const errors: FieldValidationError[] = [];
  if (!batch.batch_label || batch.batch_label.trim().length < 2 || batch.batch_label.trim().length > 128) {
    errors.push({
      recordIndex: null,
      field: "batch_label",
      message: "Batch label must be 2 to 128 characters.",
    });
  }
  if (!batch.source_name || batch.source_name.trim().length < 2 || batch.source_name.trim().length > 128) {
    errors.push({
      recordIndex: null,
      field: "source_name",
      message: "Source name must be 2 to 128 characters.",
    });
  }
  if (batch.records.length === 0) {
    errors.push({
      recordIndex: null,
      field: "records",
      message: "Add at least 1 synthetic record before submitting.",
    });
  } else if (batch.records.length > 100) {
    errors.push({
      recordIndex: null,
      field: "records",
      message: "Maximum 100 records allowed per batch.",
    });
  }

  const seenExternalIds = new Map<string, number>();
  batch.records.forEach((rec, index) => {
    errors.push(...validateSingleRecord(rec, index));
    const id = rec.external_record_id.trim();
    if (id) {
      const priorIdx = seenExternalIds.get(id);
      if (priorIdx !== undefined) {
        errors.push({
          recordIndex: index,
          field: "external_record_id",
          message: `Duplicate external_record_id '${id}' in staged batch (first seen in record #${priorIdx + 1}).`,
        });
      } else {
        seenExternalIds.set(id, index);
      }
    }
  });

  return errors;
}

const VALID_TYPES = new Set<string>(["FIR", "CDR", "UPI", "VEHICLE_ANPR"]);

export function parseUploadedIngestionJson(rawText: string): {
  batchLabel?: string;
  sourceName?: string;
  records: SyntheticIngestionRecordInput[];
  parseError: string | null;
} {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawText);
  } catch (err: unknown) {
    return {
      records: [],
      parseError: `Invalid JSON syntax: ${err instanceof Error ? err.message : "parse error"}`,
    };
  }

  if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
    const obj = parsed as Record<string, unknown>;
    if (Array.isArray(obj.records)) {
      const recs = validateRawRecordArray(obj.records);
      if (recs.error) {
        return { records: [], parseError: recs.error };
      }
      return {
        batchLabel: typeof obj.batch_label === "string" ? obj.batch_label : undefined,
        sourceName: typeof obj.source_name === "string" ? obj.source_name : undefined,
        records: recs.records,
        parseError: null,
      };
    }
    if (typeof obj.source_type === "string" && VALID_TYPES.has(obj.source_type)) {
      return {
        records: [obj as unknown as SyntheticIngestionRecordInput],
        parseError: null,
      };
    }
    return {
      records: [],
      parseError:
        "JSON object must either provide a `records` array or be a valid record with `source_type` in FIR | CDR | UPI | VEHICLE_ANPR.",
    };
  }

  if (Array.isArray(parsed)) {
    const recs = validateRawRecordArray(parsed);
    if (recs.error) {
      return { records: [], parseError: recs.error };
    }
    return { records: recs.records, parseError: null };
  }

  return {
    records: [],
    parseError: "Uploaded JSON must be an object, a `{ records: [...] }` batch, or an array of records.",
  };
}

function validateRawRecordArray(arr: unknown[]): {
  records: SyntheticIngestionRecordInput[];
  error: string | null;
} {
  if (arr.length === 0) {
    return { records: [], error: "JSON records array cannot be empty." };
  }
  for (let i = 0; i < arr.length; i += 1) {
    const item = arr[i];
    if (!item || typeof item !== "object" || Array.isArray(item)) {
      return { records: [], error: `Record #${i + 1} must be a JSON object.` };
    }
    const st = (item as Record<string, unknown>).source_type;
    if (typeof st !== "string" || !VALID_TYPES.has(st)) {
      return {
        records: [],
        error: `Record #${i + 1} has unsupported or missing source_type '${String(st ?? "")}'. Supported: FIR, CDR, UPI, VEHICLE_ANPR.`,
      };
    }
  }
  return { records: arr as SyntheticIngestionRecordInput[], error: null };
}

export function parseBackendValidationDetails(details: unknown): FieldValidationError[] {
  if (!Array.isArray(details)) return [];
  const parsed: FieldValidationError[] = [];
  for (const item of details) {
    if (!item || typeof item !== "object") continue;
    const entry = item as { loc?: unknown[]; msg?: string };
    const loc = Array.isArray(entry.loc) ? entry.loc.map(String) : [];
    let recordIndex: number | null = null;
    const bodyLoc = loc[0] === "body" ? loc.slice(1) : loc;
    if (bodyLoc[0] === "records" && bodyLoc[1] !== undefined && /^\d+$/.test(bodyLoc[1])) {
      recordIndex = Number(bodyLoc[1]);
    }
    const field =
      recordIndex !== null ? bodyLoc.slice(2).join(".") || "record" : bodyLoc.join(".") || "payload";
    parsed.push({
      recordIndex,
      field,
      message: entry.msg ?? "Invalid value",
    });
  }
  return parsed;
}
