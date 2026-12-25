import type { Metadata } from "next";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "ROYAL GYM — Command Center",
  description: "Owner operations console: members, attendance QR, billing, reports, analytics, forecast, and alerts.",
  icons: { icon: "/brand/logo.jpeg" },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[var(--rg-obsidian)] text-[var(--rg-ivory)] antialiased">
        <a href="#main-content" className="rg-skip-link">
          Skip to content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
