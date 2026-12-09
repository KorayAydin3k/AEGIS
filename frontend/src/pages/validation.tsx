"use client";

import * as React from "react";
import { apiFetch, formatPercent, formatNumber } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHeader, TableHeaderCell, TableRow } from "@/components/ui/table";
import { Separator } from "@/components/ui/separator";
import { AlertTriangle } from "lucide-react";
import { MetricCard } from "@/components/metric-card";

interface Segment {
  accounts: number;
  events: number;
  flagged: number;
  captured: number;
  missed: number;
  capture: number;
  capture_interval_95: [number, number];
  mean_prediction: number;
  observed_rate: number;
}

interface ValidationResponse {
  outcome_month: string;
  customers: number;
  training_customers: number;
  threshold: number;
  segments: {
    code_below_2: Segment;
    code_2_or_above: Segment;
  };
  models: {
    status_only: { roc_auc: number; average_precision: number; brier_score: number; log_loss: number; capture_at_10pct_capacity: number };
    xgboost: { roc_auc: number; average_precision: number; brier_score: number; log_loss: number; capture_at_10pct_capacity: number };
  };
  paired_log_loss: { mean_delta: number; lower_95: number; upper_95: number };
  paired_capacity_capture: { delta: number; lower_95: number; upper_95: number };
}

export function ValidationPage() {
  const [study, setStudy] = React.useState<ValidationResponse | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        setLoading(true);
        const data = await apiFetch<ValidationResponse>("/api/v1/dashboard/validation");
        if (!cancelled) setStudy(data);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load validation evidence");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 rounded-full border-2 border-border border-t-primary animate-spin" />
          <p className="text-muted-foreground">Loading validation evidence…</p>
        </div>
      </div>
    );
  }

  if (error || !study) {
    return (
      <div className="rounded-xl border border-destructive bg-destructive/10 p-6">
        <div className="flex items-start gap-3">
          <AlertTriangle className="h-5 w-5 text-destructive shrink-0" />
          <div>
            <h3 className="text-sm font-semibold">Unable to load validation</h3>
            <p className="text-xs text-muted-foreground">{error}</p>
          </div>
        </div>
      </div>
    );
  }

  const { segments, paired_log_loss, paired_capacity_capture, threshold } = study;

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">Model Validation</h2>
          <p className="text-sm text-muted-foreground">
            Segment study under the frozen review policy · {study.outcome_month} cohort
          </p>
        </div>
        <Badge variant="outline">
          September 2005 close
        </Badge>
      </div>

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          title="Threshold"
          value={threshold.toFixed(6)}
          unit="inclusive review cutoff"
        />
        <MetricCard
          title="Validation accounts"
          value={formatNumber(study.customers)}
          unit="development cohort"
        />
        <MetricCard
          title="Events"
          value={formatNumber(segments.code_2_or_above.events + segments.code_below_2.events)}
          unit="recorded defaults"
        />
        <MetricCard
          title="Paired log-loss delta"
          value={paired_log_loss.mean_delta.toFixed(4)}
          unit={[paired_log_loss.lower_95.toFixed(4), paired_log_loss.upper_95.toFixed(4)].join(" to ")}
        />
      </div>

      <Separator />

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Segment Capture */}
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Segment Capture at Frozen Threshold</CardTitle>
            <CardDescription>
              Share of recorded defaults captured at the frozen review threshold, by September repayment status.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-6 md:grid-cols-2">
              <SegmentPanel
                segment={segments.code_below_2}
              />
              <SegmentPanel
                segment={segments.code_2_or_above}
              />
            </div>

            <Separator className="my-4" />

            <Table>
              <TableHeader>
                <TableRow>
                  <TableHeaderCell>September code</TableHeaderCell>
                  <TableHeaderCell>Accounts</TableHeaderCell>
                  <TableHeaderCell>Flagged</TableHeaderCell>
                  <TableHeaderCell>Mean risk</TableHeaderCell>
                  <TableHeaderCell>Observed</TableHeaderCell>
                </TableRow>
              </TableHeader>
              <TableBody>
                <TableRow>
                  <TableCell className="font-medium">Code below 2</TableCell>
                  <TableCell>{formatNumber(segments.code_below_2.accounts)}</TableCell>
                  <TableCell>{formatNumber(segments.code_below_2.flagged)}</TableCell>
                  <TableCell>{formatPercent(segments.code_below_2.mean_prediction)}</TableCell>
                  <TableCell>{formatPercent(segments.code_below_2.observed_rate)}</TableCell>
                </TableRow>
                <TableRow>
                  <TableCell className="font-medium">Code 2 or above</TableCell>
                  <TableCell>{formatNumber(segments.code_2_or_above.accounts)}</TableCell>
                  <TableCell>{formatNumber(segments.code_2_or_above.flagged)}</TableCell>
                  <TableCell>{formatPercent(segments.code_2_or_above.mean_prediction)}</TableCell>
                  <TableCell>{formatPercent(segments.code_2_or_above.observed_rate)}</TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        {/* Model Comparison */}
        <Card>
          <CardHeader>
            <CardTitle>Model Comparison</CardTitle>
            <CardDescription>
              Validation measures for the repayment-code benchmark vs the 19-input XGBoost.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHeaderCell>Measure</TableHeaderCell>
                  <TableHeaderCell>Repayment code only</TableHeaderCell>
                  <TableHeaderCell>XGBoost · 19 inputs</TableHeaderCell>
                </TableRow>
              </TableHeader>
              <TableBody>
                <ModelMetricRow label="ROC-AUC" key="roc_auc" format="4" s={study.models.status_only} x={study.models.xgboost} />
                <ModelMetricRow label="Average precision" key="average_precision" format="4" s={study.models.status_only} x={study.models.xgboost} />
                <ModelMetricRow label="Log loss" key="log_loss" format="4" s={study.models.status_only} x={study.models.xgboost} />
                <ModelMetricRow label="Brier score" key="brier_score" format="4" s={study.models.status_only} x={study.models.xgboost} />
                <ModelMetricRow label="Capture at 10% capacity" key="capture_at_10pct_capacity" format="pct" s={study.models.status_only} x={study.models.xgboost} />
              </TableBody>
            </Table>

            <Separator className="my-4" />

            <div className="space-y-2">
              <p className="text-xs font-medium text-muted-foreground">Capture difference</p>
              <div className="flex items-baseline gap-1">
                <span className="text-sm font-semibold">
                  {paired_capacity_capture.delta >= 0 ? "+" : "−"}
                  {Math.abs(paired_capacity_capture.delta * 100).toFixed(2)}
                </span>
                <span className="text-xs text-muted-foreground ml-1">
                  percentage points
                </span>
              </div>
              <p className="text-xs text-muted-foreground">
                95% paired interval:{ " " }
                {paired_capacity_capture.lower_95 >= 0 ? "+" : "−"}
                {Math.abs(paired_capacity_capture.lower_95 * 100).toFixed(2)} to{" "}
                {paired_capacity_capture.upper_95 >= 0 ? "+" : "−"}
                {Math.abs(paired_capacity_capture.upper_95 * 100).toFixed(2)}
              </p>
            </div>

            <p className="mt-3 text-xs text-muted-foreground">
              Lower values favour XGBoost. The interval reflects paired resampling of validation accounts with both models held fixed.
            </p>
          </CardContent>
        </Card>

        {/* Log Loss Interval */}
        <Card>
          <CardHeader>
            <CardTitle>Paired Log-Loss Change</CardTitle>
            <CardDescription>
              XGBoost minus repayment-code benchmark, per-customer bootstrap.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex items-baseline gap-1">
              <span className="text-4xl font-semibold tabular-nums">
                {paired_log_loss.mean_delta.toFixed(4)}
              </span>
              <span className="text-xs text-muted-foreground ml-2">
                [{paired_log_loss.lower_95.toFixed(4)}, {paired_log_loss.upper_95.toFixed(4)}]
              </span>
            </div>
            <p className="mt-3 text-xs text-muted-foreground">
              {paired_log_loss.mean_delta < 0 ? "Favours XGBoost" : "Favours benchmark"} · 2,000 customer resamples, seed 42.
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Population and Methods</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">
            Both models use September-close inputs for existing Taiwanese card accounts. The target is the recorded October 2005 payment default.
            The benchmark estimates an event rate per September code on training accounts, with one prior observation at the overall training rate. Unseen codes receive the training rate.
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            Segment capture uses the frozen XGBoost threshold, including ties. Codes below 2 include undocumented values.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}

function SegmentPanel({ segment }: { segment: Segment }) {
  return (
    <div className="space-y-3">
      <div className="flex items-baseline gap-2">
        <span className="text-lg font-semibold">{formatPercent(segment.capture)}</span>
        <span className="text-xs text-muted-foreground">capture</span>
      </div>
      <div className="h-2 w-full rounded-full border border-border bg-secondary">
        <div
          className="h-full rounded-full bg-gradient-to-r from-primary to-secondary"
          style={{ width: Math.min(segment.capture * 100, 100) + "%" }}
        />
      </div>
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>{formatNumber(segment.captured)} of {formatNumber(segment.events)} captured</span>
        <span>{formatNumber(segment.missed)} missed</span>
      </div>
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>95% interval</span>
        <span>{formatPercent(segment.capture_interval_95[0])} to {formatPercent(segment.capture_interval_95[1])}</span>
      </div>
    </div>
  );
}

function ModelMetricRow({ label, key, format, s, x }: { label: string; key: string; format: string; s: Record<string, number>; x: Record<string, number> }) {
  const sVal = s[key] as number;
  const xVal = x[key] as number;

  let sFormatted: string;
  let xFormatted: string;
  if (format === "pct") {
    sFormatted = formatPercent(sVal);
    xFormatted = formatPercent(xVal);
  } else {
    const digits = format === "4" ? 4 : 2;
    sFormatted = sVal.toFixed(digits);
    xFormatted = xVal.toFixed(digits);
  }

  return (
    <TableRow>
      <TableCell className="font-medium">{label}</TableCell>
      <TableCell>{sFormatted}</TableCell>
      <TableCell className="font-medium">{xFormatted}</TableCell>
    </TableRow>
  );
}
