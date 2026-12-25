"use client";

import * as React from "react";
import { AlertTriangle, WifiOff, CloudDownload } from "lucide-react";

interface OfflineBannerProps {
  isOnline: boolean;
  onRefresh: () => void;
}

export function OfflineBanner({ isOnline, onRefresh }: OfflineBannerProps) {
  const [show, setShow] = React.useState(false);

  React.useEffect(() => {
    const handleOnline = () => {
      setShow(false);
      onRefresh();
    };
    const handleOffline = () => {
      setShow(true);
    };
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [onRefresh]);

  if (isOnline) return null;

  return (
    <div
      className="fixed bottom-4 left-1/2 -translate-x-1/2 bg-[var(--rg-gold)] text-[var(--rg-midnight)] px-6 py-3 rounded-[var(--rg-radius-md)] shadow-lg max-w-md z-50 flex items-center gap-3 animate-in fade-in-0"
      role="status"
      aria-live="polite"
    >
      <AlertTriangle className="h-5 w-5 shrink-0" aria-hidden="true" />
      <span className="font-medium">You are offline</span>
      <button
        onClick={onRefresh}
        className="ml-3 text-[var(--rg-gold)] underline underline-offset-2 hover:opacity-90"
        aria-label="Refresh"
      >
        <CloudDownload className="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  );
}