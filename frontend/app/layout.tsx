import type { Metadata } from "next";
import { Public_Sans } from "next/font/google";
import { AppProviders } from "@/components/providers/app-providers";
import { themeInitScript } from "@/components/theme-toggle";
import "./globals.css";

const publicSans = Public_Sans({ subsets: ["latin"], variable: "--font-public-sans", display: "swap" });

export const metadata: Metadata = {
  title: { default: "HealthMax AI", template: "%s | HealthMax AI" },
  description:
    "Health monitoring and evidence-cited decision support for patients, caregivers and clinicians. Informational only; not a diagnostic tool.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={publicSans.variable} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body className="min-h-dvh">
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
