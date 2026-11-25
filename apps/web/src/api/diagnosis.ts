export type DiagnosisCheck = {
  id: string;
  key: string;
  title: string;
  status: "pass" | "warn" | "fail" | "unable";
  score: number;
  max_score: number;
  summary: string;
  detail: string;
  suggestion: string;
  evidence: Record<string, unknown>;
  sort_order: number;
};

export type DiagnosisReport = {
  id: string;
  merchant_id: string | null;
  merchant_name: string;
  requested_url: string;
  final_url: string;
  status: "running" | "completed" | "failed";
  current_step: string;
  score: number | null;
  band: string;
  band_label: string;
  rule_version: string;
  extract_mode: string;
  extract_evidence: Record<string, unknown>;
  summary: string;
  error_message: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  checks: DiagnosisCheck[];
};

export type DiagnosisRules = {
  version: string;
  disclaimer: string;
  source: string;
  checks: { key: string; title: string; max_score: number }[];
};

export type DiagnosisCompare = {
  left: DiagnosisReport;
  right: DiagnosisReport;
  deltas: { key: string; title: string; left_score: number; right_score: number | null; delta: number | null }[];
};

import { apiRequest } from "./http";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return apiRequest<T>(path, init, "诊断没有开始。");
}

export function diagnosisRules() {
  return request<DiagnosisRules>("/api/diagnosis/rules");
}

export function listReports(merchantId = "") {
  const query = merchantId ? `?merchant_id=${encodeURIComponent(merchantId)}&limit=20` : "?limit=20";
  return request<DiagnosisReport[]>(`/api/diagnosis/reports${query}`);
}

export function getReport(id: string) {
  return request<DiagnosisReport>(`/api/diagnosis/reports/${id}`);
}

export function createReport(input: { merchant_id?: string; url?: string }) {
  return request<DiagnosisReport>("/api/diagnosis/reports", { method: "POST", body: JSON.stringify(input) });
}

export function compareReports(left: string, right: string) {
  return request<DiagnosisCompare>(`/api/diagnosis/reports/compare?left=${encodeURIComponent(left)}&right=${encodeURIComponent(right)}`);
}
