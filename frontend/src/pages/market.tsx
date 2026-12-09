"use client";

import * as React from "react";
import { formatNumber } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHeader, TableHeaderCell, TableRow } from "@/components/ui/table";
import { Separator } from "@/components/ui/separator";
import { AlertTriangle, RefreshCw } from "lucide-react";

interface MarketInstitution {
  institution: string;
  institution_type: string;
  source_line: number;
  cards_in_circulation: number;
  active_cards: number;
  revolving_balance: number;
}

interface MarketResponse {
  month: string;
  months: string[];
  institutions: MarketInstitution[];
  excluded_this_month: number;
  unassigned_across_snapshot: number;
  csv_sha256: string;
}

export function MarketPage() {
  const [month, setMonth] = React.useState<string | undefined>(undefined);
  const [data, setData] = React.useState<MarketResponse | null>(null);
  const [order, setOrder] = React.useState<keyof MarketInstitution>("revolving_balance");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [abort, setAbort] = React.useState<AbortController | null>(null);

  React.useEffect(() => {
    const controller = new AbortController();
    setAbort(controller);
    return () => controller.abort();
  }, []);

  const load = async (selectedMonth?: string) => {
    try {
      setLoading(true);
      setError(null);
      const query = selectedMonth ? "?month=" + selectedMonth : "";
      const res = await fetch(`/api/v1/market/taiwan-cards${query}`, {
        signal: abort!.signal,
      });
      if (!res.ok) throw new Error("Market request failed");
      const json = await res.json();
      setData(json);
      setMonth(json.month);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setError(err instanceof Error ? err.message : "Market observations could not be loaded");
    } finally {
      setLoading(false);
    }
  };

  React.useEffect(() => {
    load();
  }, []);

  if (loading && !data) {
    return (
      <div className="flex h-full items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 rounded-full border-2 border-border border-t-primary animate-spin" />
          <p className="text-muted-foreground">Loading market observations…</p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-destructive bg-destructive/10 p-6">
        <div className="flex items-start gap-3">
          <AlertTriangle className="h-5 w-5 text-destructive shrink-0" />
          <div>
            <h3 className="text-sm font-semibold">Unable to load market data</h3>
            <p className="text-xs text-muted-foreground">{error}</p>
            <button
              onClick={() => load(month)}
              className="mt-3 inline-flex items-center gap-2 rounded-md border border-input bg-background px-3 py-2 text-sm font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
            >
              <RefreshCw className="h-4 w-4" />
              Retry
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!data) return null;

  const sorted = [...data.institutions].sort((a, b) =>
    order === "institution"
      ? a.institution.localeCompare(b.institution, "zh-Hant")
      : (b[order] as number) - (a[order] as number)
  );

  const monthLabel = (value: string) => {
    const [y, m] = value.split("-").map(Number);
    return new Date(y, m - 1).toLocaleDateString("en-US", { month: "long", year: "numeric" });
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">Taiwan Card Market</h2>
          <p className="text-sm text-muted-foreground">
            Monthly institution disclosures from Taiwan’s Banking Bureau (FSC dataset 45209).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="text-xs font-medium text-muted-foreground flex items-center gap-2">
            Observation month
            <select
              value={data.month ?? ""}
              onChange={(e) => load(e.target.value)}
              className="bg-secondary border border-border rounded-md px-2 py-1.5 text-sm text-muted-foreground focus:ring-2 focus:ring-primary"
            >
              {data.months.map((m) => (
                <option key={m} value={m}>
                  {monthLabel(m)}
                </option>
              ))}
            </select>
          </label>
          <Badge variant="outline">
            SHA-256 {data.csv_sha256.slice(0, 12)}…
          </Badge>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-destructive bg-destructive/10 p-4">
          <div className="flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 text-destructive shrink-0 mt-0.5" />
            <p className="text-sm text-destructive">{error}</p>
          </div>
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Institution Observations</CardTitle>
          <CardDescription>
            {data.institutions.length} institution records shown ·{" "}
            {data.excluded_this_month} rows excluded for this month
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex items-center justify-between mb-4">
            <label className="text-xs font-medium text-muted-foreground">Order by</label>
            <select
              value={order}
              onChange={(e) => setOrder(e.target.value as keyof MarketInstitution)}
              className="bg-secondary border border-border rounded-md px-2 py-1.5 text-sm text-muted-foreground focus:ring-2 focus:ring-primary"
            >
              <option value="revolving_balance">Revolving balance · highest first</option>
              <option value="active_cards">Active cards · highest first</option>
              <option value="cards_in_circulation">Cards in circulation · highest first</option>
              <option value="institution">Institution name</option>
            </select>
          </div>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHeaderCell>Institution</TableHeaderCell>
                  <TableHeaderCell>Type</TableHeaderCell>
                  <TableHeaderCell>Cards in circulation</TableHeaderCell>
                  <TableHeaderCell>Active cards</TableHeaderCell>
                  <TableHeaderCell>Revolving balance (TWD million)</TableHeaderCell>
                </TableRow>
              </TableHeader>
              <TableBody>
                {sorted.map((item) => (
                  <TableRow key={item.source_line}>
                    <TableCell className="font-medium" lang="zh-Hant">
                      {item.institution}
                    </TableCell>
                    <TableCell className="text-muted-foreground text-sm">
                      {item.institution_type}
                    </TableCell>
                    <TableCell>{formatNumber(item.cards_in_circulation)}</TableCell>
                    <TableCell>{formatNumber(item.active_cards)}</TableCell>
                    <TableCell className="text-primary">{formatNumber(item.revolving_balance)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>

          <Separator className="my-4" />

          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>
              Across the full source file,{ " "}
              {data.unassigned_across_snapshot} excluded rows could not be assigned to a month.
              Coverage may be incomplete.
            </span>
            <span>
              Source file SHA-256: {data.csv_sha256}
            </span>
          </div>

          <p className="mt-3 text-xs text-muted-foreground">
            These data cannot be linked to the UCI account outcomes or used to evaluate the frozen model. They provide market context for a later cohort, not account-level evidence.
          </p>
          <a
            href="https://data.gov.tw/dataset/45209"
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs text-primary underline underline-offset-4 hover:text-primary/80"
          >
            Banking Bureau · dataset 45209 ↗
          </a>
        </CardContent>
      </Card>
    </div>
  );
}
