"use client";

import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";

export function NotFoundPage() {
  return (
    <div className="flex flex-col items-center justify-center text-center py-24">
      <Card>
        <CardHeader>
          <CardTitle className="text-2xl">Page not found</CardTitle>
          <CardDescription>
            The requested route is not available in the AEGIS dashboard.
          </CardDescription>
        </CardHeader>
        <CardContent className="text-center pt-0">
          <p className="text-muted-foreground">
            Available routes: <code className="text-sm font-mono text-muted-foreground">/dashboard</code>,
            <code className="text-sm font-mono text-muted-foreground">/dashboard/validation</code>,
            <code className="text-sm font-mono text-muted-foreground">/dashboard/governance</code>,
            <code className="text-sm font-mono text-muted-foreground">/dashboard/taiwan-cards</code>
          </p>
        </CardContent>
        <CardFooter className="pt-0 border-t-0">
          <button
            onClick={() => {
              window.history.pushState({}, "", "/dashboard");
              window.dispatchEvent(new PopStateEvent("popstate"));
            }}
            className="inline-flex items-center gap-2 rounded-md border border-input bg-background px-4 py-2 text-sm font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
          >
            ← Return to Overview
          </button>
        </CardFooter>
      </Card>
    </div>
  );
}
