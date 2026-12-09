"use client";

import * as React from "react";
import { RouteProvider, useRouteData } from "@/lib/router";
import { OverviewPage } from "@/pages/overview";
import { ValidationPage } from "@/pages/validation";
import { GovernancePage } from "@/pages/governance";
import { MarketPage } from "@/pages/market";
import { NotFoundPage } from "@/pages/not-found";

export function App() {
  const { pathname } = useRouteData();

  let page: React.ReactNode;
  switch (pathname) {
    case "/dashboard":
      page = <OverviewPage />;
      break;
    case "/dashboard/validation":
      page = <ValidationPage />;
      break;
    case "/dashboard/governance":
      page = <GovernancePage />;
      break;
    case "/dashboard/taiwan-cards":
    case "/dashboard/market":
      page = <MarketPage />;
      break;
    default:
      page = <NotFoundPage />;
  }

  return <>{page}</>;
}

export function MainApp() {
  return (
    <RouteProvider>
      <App />
    </RouteProvider>
  );
}
