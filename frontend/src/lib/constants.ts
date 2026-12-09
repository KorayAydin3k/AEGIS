export const COHORTS = {
  UCI_350: "uci350-2005",
  TAIWAN_FSC: "fsc-taiwan-2005",
} as const;

export const MODEL_ID_V1 = "uci350-xgb-raw-v1";
export const MODEL_ID_V2 = "uci350-xgb-raw-v2";
export const PANEL_MODEL_ID = "fsc-taiwan-panel-v1";

export interface NavItem {
  label: string;
  href: string;
  icon: string;
  disabled?: boolean;
}

export const NAVIGATION: { section: string; items: NavItem[] }[] = [
  {
    section: "WORKSPACE",
    items: [
      { label: "Overview", href: "/dashboard", icon: "LayoutDashboard" },
    ],
  },
  {
    section: "RESEARCH",
    items: [
      { label: "Model Validation", href: "/dashboard/validation", icon: "TestTube" },
      { label: "Experiments", href: "#", icon: "FlaskConical", disabled: true },
      { label: "Quantitative Analysis", href: "#", icon: "BarChart3", disabled: true },
    ],
  },
  {
    section: "RISK",
    items: [
      { label: "Risk Overview", href: "#", icon: "ShieldAlert", disabled: true },
      { label: "Credit Risk Analytics", href: "#", icon: "Activity", disabled: true },
      { label: "Risk Segmentation", href: "#", icon: "PieChart", disabled: true },
    ],
  },
  {
    section: "DATA",
    items: [
      { label: "Datasets", href: "#", icon: "Database", disabled: true },
      { label: "Data Quality", href: "#", icon: "CheckCircle2", disabled: true },
      { label: "Feature Analysis", href: "#", icon: "Layers", disabled: true },
    ],
  },
  {
    section: "PLATFORM",
    items: [
      { label: "Pipelines", href: "#", icon: "GitBranch", disabled: true },
      { label: "System Health", href: "#", icon: "Monitor", disabled: true },
      { label: "Settings", href: "#", icon: "Settings", disabled: true },
    ],
  },
] as const;

export const CHART_COLORS = {
  primary: "#4ade80",
  secondary: "#3b82f6",
  accent: "#22d3ee",
  warning: "#fbbf24",
  destructive: "#ef4444",
  muted: "#64748b",
} as const;
