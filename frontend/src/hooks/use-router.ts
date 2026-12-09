import * as React from "react";
import { useCallback, useState } from "react";

export interface RouterHook {
  pathname: string;
  push: (href: string) => void;
  replace: (href: string) => void;
}

export function useRouter(): RouterHook {
  const [pathname, setPathname] = useState("/dashboard");

  const push = useCallback((href: string) => {
    setPathname(href);
    window.history.pushState({}, "", href);
  }, []);

  const replace = useCallback((href: string) => {
    setPathname(href);
    window.history.replaceState({}, "", href);
  }, []);

  return { pathname, push, replace };
}

export function usePathname(): string {
  const [pathname, setPathname] = useState(
    typeof window !== "undefined" ? window.location.pathname : "/dashboard",
  );

  React.useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  return pathname;
}
