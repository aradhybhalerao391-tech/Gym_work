import type { Metadata } from "next";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "ROYAL GYM — Member Portal",
  description: "Your gym, privately. Membership, verified attendance, workouts, progress, and support.",
  icons: { icon: "/brand/logo.jpeg" },
  manifest: "/manifest.json",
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