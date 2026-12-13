export type Workspace = {
  id: string; token: string; name: string; reporting_currency: string;
  period_start: string | null; period_end: string | null; demo: boolean; revision: number;
};
export type Inclusion = "verified" | "provisional" | "unknown" | "fx_pending" | "possible_duplicate" | "excluded" | "processing" | "outside_period" | "payment_held";
export type Fx = {
  id: string; base: string; quote: string; requested_date: string; observed_date: string;
  rate: string; source: string; providers: { key?: string; date?: string; rate?: string }[]; fetched_at: string | null;
};
export type Candidate = { receipt_id: string; filename: string; reason: string; decision: string | null };
export type Row = {
  id: string; filename: string; pages: number; revision: number; merchant: string | null;
  date: string | null; currency: string | null; total: string | null; tax: string | null; tax_evidence: string;
  category: string | null; converted: string | null; inclusion: Inclusion; source_type?: string; extraction_source?: string; fx: Fx | null;
  flags: string[]; duplicates: Candidate[];
  payment_evidence?: "review" | "supported" | "reviewed"; needs_review?: boolean;
  job: { id: string; state: string; progress: string; attempt: number; error: string | null };
};
export const needsReview = (row: Row) => row.needs_review ?? (
  !["outside_period", "excluded", "processing"].includes(row.inclusion) &&
  (row.inclusion !== "verified" || ["conflict", "partial"].includes(row.tax_evidence))
);
export type Usage = { receipt_id?: string | null; provider: string; model: string; actual_model?: string; purpose: string; status: string; ms?: number; fallback_reason?: string | null };
export type Point = {label: string; amount: string; receipt_ids: string[]; contributions?: Record<string, string>};
export type DashboardData = {
  processed: number; review: number; average: string | null; largest: Point | null;
  trend: Point[]; monthly: Point[]; categories: Point[]; merchants: Point[]; coverage: Point[];
  currencies: (Point & {count: number; original: string})[];
  tax: {known: Point | null; covered: number; eligible: number; confirmed: number;
    months: (Point & {parts: Record<string, Point>})[]};
};
export type Snapshot = {
  fingerprint: string; currency: string; period_start: string | null; period_end: string | null;
  rows: Row[]; counts: Record<Inclusion, number>; totals: Record<"verified" | "provisional" | "refunds", string>;
  evidence_counts: {evaluated: number; source_backed: number; human_confirmed: number};
  dashboard: DashboardData; usage: Usage[];
  reconciliation_summary: {reconciled: number; unmatched: number; held: number};
  ai_providers?: string[];
  call_budget: {used: number; cap: number; service_limit_reached: boolean; enabled: boolean; reset_at?: string};
};
export type Field = {
  value: string | null; confidence: string; status: string; reasons: string[];
  quote: string | null; page: number | null; evidence_ref: string | null; alternatives: string[]; ai_candidates?: string[];
  source_kind: string | null;
};
export type Evidence = { id: string; page: number; kind: string; text: string; box: number[] | null };
export type TaxEdit = {amount: string | null; rate: string | null};
export type TaxComponent = TaxEdit & {
  id: string; label: string; evidence_ref: string | null; original_evidence_ref?: string | null;
  quote: string; page: number; confidence: string; status: string; alternatives?: string[];
};
export const taxLabel = (label: string) => ({
  cgst: "CGST", sgst: "SGST", igst: "IGST", utgst: "UTGST", gst: "GST", vat: "VAT", cess: "Cess",
  "sales tax": "Sales tax", tax: "Unallocated tax",
})[label] ?? label;
export type Classification = Record<"document_kind" | "total_kind" | "direction" | "status" | "purpose" | "method", string> & {
  masked_reference?: string | null; locked_kind?: boolean; source_payment?: Partial<Record<"direction" | "status", string>>;
};
export type Receipt = Row & {
  classification: Classification;
  fields: Record<string, Field>; evidence: Evidence[]; fingerprint: string;
  payment_reread_available?: boolean;
  result: {
    verification_error?: string | null;
    arithmetic?: string; expected?: string | null; source?: string;
    tax_treatment?: string; tax_treatment_source?: string | null;
    equation?: {key: string; amount: string}[];
    tax_summary?: {status: string; printed: string | null; derived: string | null; printed_type: string | null;
      printed_scope: string; effective_source?: "reviewed" | "derived" | "printed" | null; reviewed: string | null; components: TaxComponent[]};
  };
  audit: { kind: string; revision: number; created: string; data: Record<string, unknown> }[];
};
export type Proof = Snapshot & { kind: Inclusion; stale: boolean; included: Row[]; other: Row[]; method: string };
export type UploadResult = { name: string; receipt_id?: string; state?: string; error?: string };
export type Answer = {
  answer: string; interpretation: string; fingerprint: string; navigation?: "reconciliation" | "groups" | "business"; group_id?: string;
  query_plan?: Record<string, string | null>;
  citations: { id: string; merchant: string; date: string | null; amount: string | null; rate: string | null; rate_date: string | null }[];
};
export type Ready = { status: string; ocr: boolean; ai_configured: boolean; ai_providers?: string[]; mode: string };

export const statusLabels: Record<Inclusion, string> = {
  verified: "Verified", provisional: "Needs review", unknown: "Unknown amount or date", fx_pending: "FX pending",
  possible_duplicate: "Possible duplicate", excluded: "Excluded duplicate", processing: "Processing", outside_period: "Outside period", payment_held: "Payment or credit held",
};
export const categories = ["food", "travel", "accommodation", "shopping", "subscriptions", "office", "other"];
export const currencies = ["INR", "USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF", "SGD", "AED", "KWD"];
export const fieldLabels: Record<string, string> = {
  merchant: "Merchant", date: "Receipt date", currency: "Currency", total: "Printed total", tax: "Printed tax",
  category: "Category", invoice_number: "Invoice reference", subtotal: "Subtotal", discount: "Discount",
  tip: "Tip", service_charge: "Service charge", shipping: "Shipping", rounding: "Rounding",
};
export const stages: Record<string, string> = {
  queued: "Queued", prepare: "Preparing source", ocr_evidence: "Reading source", extract: "Extracting fields",
  match_evidence: "Matching evidence", validate: "Checking amounts", targeted_verify: "Re-reading uncertain fields",
  review: "Routing to review", historical_fx: "Checking historical FX", saved: "Saved",
};
export function processingMessage(code: string) {
  const messages: Record<string, string> = {
    ai_daily_quota: "The daily AI quota is exhausted. OCR can continue.",
    verification_allowance_used: "The targeted reread was already used for this receipt.",
    rate_limited: "The model provider is temporarily rate limited.",
    budget_or_verification_used: "The daily AI budget or the receipt’s reread allowance has been reached.",
    provider_timeout_or_network: "The model provider timed out or could not be reached.",
    invalid_provider_output: "The model returned an unreadable response.",
    provider_safety_blocked: "The model declined the input. Review the source directly.",
    no_readable_ocr: "No readable text was found. Try a sharper scan or review the original.",
    no_improved_payment_evidence: "The new reading could not establish the payment. Your saved verification is still available.",
    lease_expired: "Processing was interrupted. Reprocess the stored original to try again.",
    private_storage_unavailable: "Private storage could not be reached. The document can be retried.",
    document_processing_error: "Processing paused. Try again from the receipt.",
    provider_not_configured: "No model route is configured.",
  };
  return messages[code] ?? code.replaceAll("_", " ");
}
export const formatFlag = (flag: string) => {
  const labels: Record<string, string> = {
    TOTAL_MISMATCH: "Printed total differs from the breakdown", DOCUMENT_KIND_REVIEW: "Document type needs review",
    PAYMENT_PURPOSE_REVIEW: "Confirm the payment purpose", PAYMENT_STATUS_REVIEW: "Confirm the payment status",
    PAYMENT_DIRECTION_REVIEW: "Confirm whether money was sent or received",
    PAYMENT_DIRECTION_CONFLICT: "Payment direction contradicts the original",
    PAYMENT_STATUS_CONFLICT: "Payment status contradicts the original",
    PAYMENT_PURPOSE_CONFLICT: "An incoming payment cannot be a merchant expense",
    TOTAL_SEMANTICS_REVIEW: "Confirm what the amount represents",
    MODEL_RETRY_AVAILABLE: "AI extraction unavailable", INVALID_MINOR_UNIT: "Amount has invalid currency precision",
    TAX_COMPONENT_MISMATCH: "Tax amounts or components disagree",
    REFUND_NEEDS_EVIDENCE: "Refund direction needs source evidence",
  };
  return labels[flag] ?? flag.toLowerCase().replaceAll("_", " ").replace(/^./, ch => ch.toUpperCase());
};
export const currencyText = (amount: string | null, currency: string | null, includeCode = true) => {
  if (amount === null) return "—";
  const [whole, fraction] = amount.split(".");
  const formatted = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (fraction ? `.${fraction}` : "");
  return `${includeCode && currency ? `${currency} ` : ""}${formatted}`;
};

const base = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}
export async function api(path: string, token?: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", token.startsWith("Receiptor ") ? token : `Bearer ${token}`);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(base + path, { ...init, headers, cache: "no-store", signal: init.signal ?? AbortSignal.timeout(55000) });
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") throw err;
    throw new ApiError("The receipt service could not be reached. Retry to reconnect.", 0);
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({})) as { message?: string };
    const unavailable = [502, 503, 504].includes(response.status);
    throw new ApiError(error.message ?? (unavailable
      ? "The receipt service is waking up or temporarily unavailable. Try again in a moment."
      : `Request failed (${response.status}).`), response.status);
  }
  return response;
}
export async function json<T>(path: string, token?: string, init?: RequestInit): Promise<T> {
  return (await api(path, token, init)).json() as Promise<T>;
}
export async function download(path: string, token: string, filename: string) {
  const response = await api(path, token);
  const href = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = href;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(href), 2000);
}
