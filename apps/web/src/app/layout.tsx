import type { Metadata } from "next";
import { Providers } from "@/components/Providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "VisionPilot — Agentic Multi-Camera Calibration & Imaging Framework",
  description:
    "Physical AI framework for closed-loop smartphone camera control, deterministic CV image quality assessment, and multi-device acquisition.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
