"use client";

export interface MetricCardProps {
  title: string;
  value: string | number;
  unit?: string;
  delta?: string;
  deltaVariant?: "positive" | "negative" | "neutral";
  trend?: "up" | "down" | "neutral";
}

export function MetricCard({
  title,
  value,
  unit,
  delta,
  deltaVariant = "neutral",
  trend = "neutral",
}: MetricCardProps) {
  const deltaColor =
    deltaVariant === "positive"
      ? "text-green-400"
      : deltaVariant === "negative"
        ? "text-red-400"
        : "text-muted-foreground";

  return (
    <div className="rounded-xl border border-border bg-card p-5">
      <div className="flex items-baseline gap-1">
        <span className="text-sm font-medium text-muted-foreground">{title}</span>
        <span className="text-3xl font-semibold tabular-nums">{value}</span>
        {unit && <span className="text-sm text-muted-foreground">{unit}</span>}
      </div>
      {delta && (
        <div className="mt-2 flex items-center gap-1">
          <span className={`text-xs font-medium ${deltaColor}`}>
            {trend === "up" ? "▲" : trend === "down" ? "▼" : ""} {delta}
          </span>
        </div>
      )}
      <p className="mt-1 text-xs text-muted-foreground">
        Last updated · real-time
      </p>
    </div>
  );
}
