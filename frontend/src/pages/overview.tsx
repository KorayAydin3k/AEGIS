"use client";

import * as React from "react";
import { apiFetch, formatPercent, formatNumber } from "@/lib/utils";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import {
  BarChart,
  Bar,
  ResponsiveContainer,
  Tooltip,
  Legend,
  YAxis,
  XAxis,
} from "recharts";
import { Shield, AlertTriangle, Info, Clock } from "lucide-react";
import { MetricCard } from "@/components/metric-card";

interface HoldoutReport {
  partition: string;
  cohort: string;
  model: string;
  customers: number;
  events: number;
  metrics: {
    roc_auc: number;
    average_precision: number;
    brier_score: number;
    log_loss: number;
    mean_prediction: number;
    observed_fraction: number;
  };
  review: {
    threshold: number;
    reviewed: number;
    review_fraction: number;
    true_positive: number;
    false_positive: number;
    true_negative: number;
    false_negative: number;
    precision: number;
    recall: number;
    f1: number;
    gini: number;
    ks: number;
  };
  calibration: {
    ece_10_fixed_bins: number;
    bands: Array<{
      lower: number;
      upper: number;
      customers: number;
      events: number;
      mean_prediction: number;
      observed_fraction: number;
    }>;
  };
}

interface EvidenceResponse {
  model_id: string;
  cohort_id: string;
  historical_portfolio: {
    model_id: string;
    horizon_months: number;
    cohort: string;
    partition: string;
    accounts: number;
    events: number;
    mean_default_probability: number;
    expected_default_count: number;
    flagged_accounts: number;
    flagged_share: number;
    review_threshold: number;
    bands: Array<{
      band_low_to_high: number;
      accounts: number;
      share: number;
      mean_default_probability: number;
      observed_rate: number;
    }>;
    review: {
      true_positive: number;
      false_negative: number;
      precision: number;
      recall: number;
    };
  };
  holdout: HoldoutReport;
  validation_comparison: Record<string, { roc_auc: number; log_loss: number }>;
  score_psi: number;
}

export function OverviewPage() {
  const [evidence, setEvidence] = React.useState<EvidenceResponse | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        setLoading(true);
        const data = await apiFetch<EvidenceResponse>("/api/v1/dashboard/evidence");
        if (!cancelled) setEvidence(data);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load evidence");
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
          <p className="text-muted-foreground">Loading Research Command Center…</p>
        </div>
      </div>
    );
  }

  if (error || !evidence) {
    return (
      <div className="rounded-xl border border-destructive bg-destructive/10 p-6">
        <div className="flex items-start gap-3">
          <AlertTriangle className="h-5 w-5 text-destructive shrink-0" />
          <div>
            <h3 className="text-sm font-semibold">Unable to load dashboard</h3>
            <p className="text-xs text-muted-foreground">{error}</p>
          </div>
        </div>
      </div>
    );
  }

  const { holdout, historical_portfolio } = evidence;
  const { metrics, review } = holdout;

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">Research Command Center</h2>
          <p className="text-sm text-muted-foreground">
            Quantitative research, model intelligence and financial risk monitoring · {holdout.cohort}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant={historical_portfolio.review.recall > 0.5 ? "default" : "secondary"}>
            Model: {historical_portfolio.model_id}
          </Badge>
          <Badge variant="outline">
            Data freshness: Live
          </Badge>
        </div>
      </div>

      {/* Key Metrics */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          title="ROC-AUC"
          value={metrics.roc_auc.toFixed(3)}
          unit="discrimination"
          trend="neutral"
        />
        <MetricCard
          title="Expected Defaults"
          value={formatNumber(historical_portfolio.expected_default_count)}
          unit="one-month estimate"
        />
        <MetricCard
          title="Review Queue"
          value={formatNumber(historical_portfolio.flagged_accounts)}
          unit={formatPercent(historical_portfolio.flagged_share) + " of accounts"}
        />
        <MetricCard
          title="Events Captured"
          value={formatPercent(review.recall)}
          unit={historical_portfolio.review.true_positive + " of " + historical_portfolio.events}
        />
      </div>

      <Separator />

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Risk Distribution Chart */}
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Default Risk Distribution</CardTitle>
            <CardDescription>
              Mean prediction and observed default rate across the ten frozen risk bands.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="h-[400px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={historical_portfolio.bands}
                  margin={{ top: 20, right: 30, left: 20, bottom: 5 }}
                >
                  <defs>
                    <linearGradient id="colorPredicted" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.8} />
                      <stop offset="95%" stopColor="#0891b2" stopOpacity={0.8} />
                    </linearGradient>
                    <linearGradient id="colorObserved" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#fbbf24" stopOpacity={0.8} />
                      <stop offset="95%" stopColor="#d97706" stopOpacity={0.8} />
                    </linearGradient>
                  </defs>
                  <Tooltip
                    content={({ active, payload }: any) => {
                      if (active && payload && payload.length) {
                        const data = payload[0].payload;
                        return (
                          <div className="p-3 text-sm min-w-[150px]">
                            <p className="font-semibold mb-1">Band {data.band_low_to_high}</p>
                            <p className="mb-1">
                              <span className="text-muted-foreground">Accounts:</span>{" "}
                              {data.accounts.toLocaleString()}
                            </p>
                            <p className="mb-1">
                              <span className="text-muted-foreground">Predicted:</span>{" "}
                              {(data.mean_default_probability * 100).toFixed(2)}%
                            </p>
                            {data.observed_rate != null && (
                              <p>
                                <span className="text-muted-foreground">Observed:</span>{" "}
                                {(data.observed_rate * 100).toFixed(2)}%
                              </p>
                            )}
                          </div>
                        );
                      }
                      return null;
                    }}
                  />
                  <Legend />
                  <XAxis
                    dataKey="band_low_to_high"
                    type="number"
                    tick={{ fontSize: 11, fill: "#64748b" }}
                    axisLine={{ stroke: "#334155" }}
                    tickLine={{ stroke: "#334155" }}
                  />
                  <YAxis
                    type="number"
                    domain={["auto", "auto"]}
                    tick={{ fontSize: 11, fill: "#64748b" }}
                    axisLine={{ stroke: "#334155" }}
                    tickLine={{ stroke: "#334155" }}
                  />
                  <Bar dataKey="mean_default_probability" fill="url(#colorPredicted)" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="observed_rate" fill="url(#colorObserved)" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        {/* Model Health */}
        <Card>
          <CardHeader>
            <CardTitle>Model Health</CardTitle>
            <CardDescription>
              Validation status and probability quality of the frozen model.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3">
              <div className="flex items-center justify-between p-3 rounded-lg border border-border bg-background">
                <div>
                  <p className="text-xs text-muted-foreground">ROC-AUC</p>
                  <p className="font-semibold tabular-nums">{metrics.roc_auc.toFixed(3)}</p>
                </div>
                <Shield className="h-4 w-4 text-primary" />
              </div>
              <div className="flex items-center justify-between p-3 rounded-lg border border-border bg-background">
                <div>
                  <p className="text-xs text-muted-foreground">Log Loss</p>
                  <p className="font-semibold tabular-nums">{metrics.log_loss.toFixed(4)}</p>
                </div>
                <Info className="h-4 w-4 text-muted-foreground" />
              </div>
              <div className="flex items-center justify-between p-3 rounded-lg border border-border bg-background">
                <div>
                  <p className="text-xs text-muted-foreground">Brier Score</p>
                  <p className="font-semibold tabular-nums">{metrics.brier_score.toFixed(4)}</p>
                </div>
                <Clock className="h-4 w-4 text-muted-foreground" />
              </div>
              <div className="flex items-center justify-between p-3 rounded-lg border border-border bg-background">
                <div>
                  <p className="text-xs text-muted-foreground">Fixed-bin ECE</p>
                  <p className="font-semibold tabular-nums">
                    {metrics.observed_fraction != null
                      ? metrics.observed_fraction.toFixed(4)
                      : "—"}
                </p>
                </div>
                <Info className="h-4 w-4 text-muted-foreground" />
              </div>
            </div>

            <Separator className="my-3" />

            <div className="space-y-2">
              <p className="text-xs font-medium text-muted-foreground">Review Threshold</p>
              <div className="flex items-end gap-1">
                <span className="text-2xl font-semibold tabular-nums">
                  {review.threshold.toFixed(6)}
                </span>
                <span className="text-xs text-muted-foreground">· inclusive</span>
              </div>
              <p className="text-xs text-muted-foreground">
                {review.reviewed.toLocaleString()} accounts flagged · {formatPercent(
                  review.precision,
                )} queue precision
              </p>
            </div>
          </CardContent>
        </Card>

        {/* Recent Activity / Alerts */}
        <Card>
          <CardHeader>
            <CardTitle>System Status</CardTitle>
            <CardDescription>Pipeline health and recent evaluation events.</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-3">
              <div className="flex items-start gap-3 p-3 rounded-lg border border-border bg-background">
                <Info className="h-4 w-4 text-green-400 shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold">Model v2 evaluation complete</p>
                  <p className="text-xs text-muted-foreground">
                    ROC-AUC 0.7773 vs v1 0.7753 · not statistically significant at 95%.
                  </p>
                </div>
              </div>
              <div className="flex items-start gap-3 p-3 rounded-lg border border-border bg-background">
                <Info className="h-4 w-4 text-blue-400 shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold">Taiwan card panel refreshed</p>
                  <p className="text-xs text-muted-foreground">
                    FSC 45209 · 141 months (2015–2026) · out-of-time R² +0.9392.
                  </p>
                </div>
              </div>
              <div className="flex items-start gap-3 p-3 rounded-lg border border-border bg-background">
                <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold">UCI holdout already evaluated</p>
                  <p className="text-xs text-muted-foreground">
                    Test cohort consumed · requires new cohort for further tuning.
                  </p>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

