import type { Metadata } from "next";
import { Public_Sans, Urbanist } from "next/font/google";
import { AppProviders } from "@/components/providers/app-providers";
import { themeInitScript } from "@/components/theme-toggle";
import "./globals.css";

// Body text: Public Sans (sturdy, readable at small sizes). Headings: Urbanist (light, geometric).
const publicSans = Public_Sans({ subsets: ["latin"], variable: "--font-public-sans", display: "swap" });
const urbanist = Urbanist({ subsets: ["latin"], variable: "--font-urbanist", display: "swap", weight: ["300", "400", "500", "600"] });

export const metadata: Metadata = {
  title: { default: "HealthMax AI", template: "%s | HealthMax AI" },
  description:
    "Health monitoring and evidence-cited decision support for patients, caregivers and clinicians. Informational only; not a diagnostic tool.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${publicSans.variable} ${urbanist.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body className="min-h-dvh">
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
