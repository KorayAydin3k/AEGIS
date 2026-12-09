import * as React from "react";
import { useCallback, useState, createContext, useContext, useEffect, type ReactNode } from "react";

export interface RouteContext {
  pathname: string;
  push: (href: string) => void;
}

const RouteContext = createContext<RouteContext | null>(null);

export function RouteProvider({ children }: { children: ReactNode }) {
  const [pathname, setPathname] = useState(
    typeof window !== "undefined" ? window.location.pathname : "/dashboard",
  );

  const push = useCallback((href: string) => {
    setPathname(href);
    window.history.pushState({}, "", href);
  }, []);

  const value: RouteContext = { pathname, push };

  useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  return React.createElement(RouteContext.Provider, { value }, children);
}

export function useRouteData() {
  const ctx = useContext(RouteContext);
  if (!ctx) throw new Error("useRouteData must be used within RouteProvider");
  return ctx;
}

export function Outlet({ children }: { children: ReactNode }) {
  return React.createElement(React.Fragment, null, children);
}
