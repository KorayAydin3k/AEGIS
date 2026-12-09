"use client";

import * as React from "react";
import { apiFetch } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHeader, TableHeaderCell, TableRow } from "@/components/ui/table";
import { AlertTriangle } from "lucide-react";

interface DemographicsGroup {
  selection: {
    count: number;
    denominator: number;
    rate: number | null;
    wilson_95: [number | null, number | null] | null;
  };
}

interface DemographicsResponse {
  outcome_month: string;
  accounts: number;
  flagged: number;
  groups: Record<string, Record<string, DemographicsGroup>>;
}

export function GovernancePage() {
  const [card, setCard] = React.useState<string | null>(null);
  const [cardError, setCardError] = React.useState<string | null>(null);
  const [audit, setAudit] = React.useState<DemographicsResponse | null>(null);
  const [auditError, setAuditError] = React.useState<string | null>(null);
  const [dimension, setDimension] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);

  React.useEffect(() => {
    let cancelled = false;
    const loadCard = async () => {
      try {
        const text = await apiFetch<string>("/api/v1/governance/model-card");
        if (!cancelled) setCard(text);
      } catch (err) {
        if (!cancelled) setCardError(err instanceof Error ? err.message : "Model card unavailable");
      }
    };
    const loadAudit = async () => {
      try {
        const data = await apiFetch<DemographicsResponse>("/api/v1/governance/demographics");
        if (!cancelled) {
          setAudit(data);
          if (data.groups && Object.keys(data.groups).length > 0) {
            setDimension(Object.keys(data.groups)[0]);
          }
        }
      } catch (err) {
        if (!cancelled) setAuditError(err instanceof Error ? err.message : "Demographic audit unavailable");
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    loadCard();
    loadAudit();
    return () => { cancelled = true; };
  }, []);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 rounded-full border-2 border-border border-t-primary animate-spin" />
          <p className="text-muted-foreground">Loading governance…</p>
        </div>
      </div>
    );
  }

  const currentDimension = dimension && audit ? audit.groups[dimension] : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">Model Governance</h2>
          <p className="text-sm text-muted-foreground">
            Published research model card and demographic validation audit.
          </p>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Model Card */}
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Model Card</CardTitle>
            <CardDescription>
              Published research model card from the versioned repository files.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {cardError ? (
              <div className="rounded-lg border border-destructive bg-destructive/10 p-4">
                <div className="flex items-start gap-2">
                  <AlertTriangle className="h-4 w-4 text-destructive shrink-0 mt-0.5" />
                  <p className="text-sm text-destructive">{cardError}</p>
                </div>
              </div>
            ) : card ? (
              <div className="prose prose-sm max-w-none text-muted-foreground">
                {card.split("\n\n").map((para, i) => (
                  <p key={i} className="mb-4 whitespace-pre-line">
                    {para}
                  </p>
                ))}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">Model card not available.</p>
            )}
          </CardContent>
        </Card>

        {/* Demographic Audit */}
        <Card>
          <CardHeader>
            <CardTitle>Demographic Review Audit</CardTitle>
            <CardDescription>
              Selection rates across validation cohort partitions with 95% Wilson intervals.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {auditError ? (
              <div className="rounded-lg border border-destructive bg-destructive/10 p-4">
                <div className="flex items-start gap-2">
                  <AlertTriangle className="h-4 w-4 text-destructive shrink-0 mt-0.5" />
                  <p className="text-sm text-destructive">{auditError}</p>
                </div>
              </div>
            ) : !audit ? (
              <p className="text-sm text-muted-foreground">Loading audit…</p>
            ) : (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-medium text-muted-foreground">
                    Group by
                  </label>
                  <select
                    value={dimension ?? ""}
                    onChange={(e) => setDimension(e.target.value)}
                    className="bg-secondary border border-border rounded-md px-2 py-1.5 text-sm text-muted-foreground focus:ring-2 focus:ring-primary"
                  >
                    {Object.keys(audit.groups).map((key) => (
                      <option key={key} value={key}>
                        {key.replaceAll("_", " ")}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="text-xs text-muted-foreground mb-2">
                  {audit.outcome_month} · {formatNumber(audit.accounts)} validation accounts ·
                  {formatNumber(audit.flagged)} flagged
                </div>

                <div className="rounded-lg border border-border bg-background overflow-hidden">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHeaderCell>Group</TableHeaderCell>
                        <TableHeaderCell>Flagged / accounts</TableHeaderCell>
                        <TableHeaderCell>Selection rate</TableHeaderCell>
                        <TableHeaderCell>95% Wilson interval</TableHeaderCell>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {currentDimension
                        ? Object.entries(currentDimension).map(([name, group]) => (
                            <TableRow key={name}>
                              <TableCell className="font-medium">
                                {name.replaceAll("_", " ")}
                              </TableCell>
                              <TableCell>
                                {formatNumber(group.selection.count)} /
                                {formatNumber(group.selection.denominator)}
                              </TableCell>
                              <TableCell>
                                {group.selection.rate == null ? (
                                  <span className="text-muted-foreground">Undefined</span>
                                ) : (
                                  (group.selection.rate * 100).toFixed(2) + "%"
                                )}
                              </TableCell>
                              <TableCell>
                                {group.selection.wilson_95?.every((x) => x != null)
                                  ? group.selection.wilson_95
                                      .map((x) => (x as number) * 100)
                                      .map((x) => x.toFixed(2))
                                      .join(" – ") + "%"
                                  : "Undefined"
                                }
                              </TableCell>
                            </TableRow>
                          ))
                        : <TableRow><TableCell colSpan={4} className="text-muted-foreground text-center py-4">No data</TableCell></TableRow>}
                    </TableBody>
                  </Table>
                </div>

                <p className="text-xs text-muted-foreground">
                  Each dimension partitions the same validation cohort. Rates describe the frozen review policy. Causes, intervention effects, intersectional outcomes and parity in a later population require further evidence.
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function formatNumber(value: number): string {
  return value.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  });
}
