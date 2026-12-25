"use client";

import * as React from "react";
import { MotionConfig } from "motion/react";
import { ToastProvider } from "@royal-gym/ui";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <MotionConfig reducedMotion="user">
      <ToastProvider>{children}</ToastProvider>
    </MotionConfig>
  );
}
