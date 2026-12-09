"use client";

import * as React from "react";
import { usePathname, useRouter } from "@/hooks/use-router";
import { NAVIGATION } from "@/lib/constants";
import { cn } from "@/lib/utils";
import {
  LayoutDashboard,
  ShieldAlert,
  Database,
  Monitor,
  Settings,
  TestTube,
  FlaskConical,
  BarChart3,
  Activity,
  PieChart,
  GitBranch,
  ChevronRight,
  X,
  Menu,
} from "lucide-react";

const ICON_MAP: Record<string, React.ElementType> = {
  LayoutDashboard,
  ShieldAlert,
  Database,
  Monitor,
  Settings,
  TestTube,
  FlaskConical,
  BarChart3,
  Activity,
  PieChart,
  GitBranch,
};

export interface SidebarNavigationProps {
  className?: string;
}

export function SidebarNavigation({ className }: SidebarNavigationProps) {
  const pathname = usePathname();
  const router = useRouter();

  return (
    <aside
      className={cn(
        "fixed inset-y-0 left-0 z-50 w-64 border-r border-border bg-secondary/50",
        className,
      )}
    >
      <nav className="flex h-full flex-col p-4 space-y-4">
        {NAVIGATION.map((section) => (
          <div key={section.section} className="space-y-1">
            <h3 className="px-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
              {section.section}
            </h3>
            {section.items.map((item) => {
              const isActive = pathname === item.href;
              const Icon = ICON_MAP[item.icon];
              return (
                <button
                  key={item.label}
                  onClick={() => {
                    if (!item.disabled && item.href !== "#") {
                      router.push(item.href);
                    }
                  }}
                  disabled={item.disabled}
                  className={cn(
                    "flex w-full items-center rounded-md px-3 py-2 text-sm font-medium transition-colors",
                    isActive
                      ? "bg-primary text-primary-foreground"
                      : item.disabled
                        ? "text-muted-foreground/50"
                        : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                  )}
                >
                  {Icon && <Icon className="mr-3 h-4 w-4 shrink-0" />}
                  {item.label}
                  {!item.disabled && item.href !== "#" && (
                    <ChevronRight className="ml-auto h-3 w-3 shrink-0 opacity-50" />
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </nav>
    </aside>
  );
}

export interface TopNavigationProps {
  onMenuClick: () => void;
  className?: string;
}

export function TopNavigation({ onMenuClick, className }: TopNavigationProps) {
  return (
    <header
      className={cn(
        "fixed top-0 left-0 right-0 z-40 border-b border-border bg-background/95 backdrop-blur supports-[backdrop-blur]:bg-background/80",
        className,
      )}
    >
      <div className="flex h-14 items-center justify-between px-4">
        <button
          onClick={onMenuClick}
          className="mr-2 inline-flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-accent-foreground focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
        >
          <Menu className="h-4 w-4" />
          <span className="sr-only">Open main menu</span>
        </button>
        <div className="flex flex-1 items-center justify-between">
          <div className="flex items-center gap-3">
            <a href="/dashboard" className="flex items-center gap-2">
              <LayoutDashboard className="h-5 w-5 text-primary" />
              <span className="font-semibold tracking-tight">AEGIS</span>
            </a>
          </div>
          <div className="flex items-center gap-4">
            <button
              className="relative inline-flex h-9 w-9 items-center justify-center rounded-full text-muted-foreground hover:bg-accent focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
            >
              <span className="sr-only">User settings</span>
              <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <circle cx="12" cy="8" r="7" />
                <path d="M5 21c1.9 0 3.5-1.6 3.9-3.5h10.2c0.4 1.9 2 3.5 3.9 3.5" />
              </svg>
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}

export interface PageHeaderProps {
  title: string;
  description?: string;
  breadcrumbs?: Array<{ label: string; href: string }>;
  className?: string;
}

export function PageHeader({
  title,
  description,
  breadcrumbs,
  className,
}: PageHeaderProps) {
  return (
    <div className={cn("flex w-full flex-col justify-between gap-4", className)}>
      <div className="flex flex-col space-y-1">
        {breadcrumbs && breadcrumbs.length > 0 && (
          <div className="flex items-center gap-1">
            {breadcrumbs.map((crumb, i) => (
              <React.Fragment key={crumb.label}>
                <a
                  href={crumb.href}
                  className="text-xs text-muted-foreground hover:text-foreground"
                >
                  {crumb.label}
                </a>
                {i < breadcrumbs.length - 1 && (
                  <ChevronRight className="mx-1 h-3.5 w-3.5 text-muted-foreground" />
                )}
              </React.Fragment>
            ))}
          </div>
        )}
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="text-sm text-muted-foreground">{description}</p>}
      </div>
    </div>
  );
}

export interface ApplicationShellProps {
  children: React.ReactNode;
}

export function ApplicationShell({ children }: ApplicationShellProps) {
  const [sidebarOpen, setSidebarOpen] = React.useState(false);

  return (
    <div className="relative flex h-screen flex-col overflow-hidden">
      <button
        onClick={() => setSidebarOpen((prev) => !prev)}
        className="fixed top-4 left-4 z-50 lg:hidden"
        aria-label="Toggle navigation"
      >
        {sidebarOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
      </button>
      <SidebarNavigation className={cn("translate-x-0 transition-transform duration-300", sidebarOpen ? "translate-x-0" : "-translate-x-full")} />
      <div className="flex flex-col flex-1 overflow-hidden pt-14 lg:pl-64 lg:pt-0">
        <TopNavigation onMenuClick={() => setSidebarOpen((prev) => !prev)} />
        <main className="flex-1 overflow-y-auto bg-background p-6 lg:p-8">
          {children}
        </main>
      </div>
    </div>
  );
}
