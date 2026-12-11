import type { Metadata, Viewport } from "next";
import LiveSyncBootstrap from "@/components/LiveSyncBootstrap";
import "./globals.css";

// Nonce-based CSP (see src/proxy.ts) requires per-request rendering.
export const dynamic = "force-dynamic";

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
  themeColor: "#FAF7F2",
  colorScheme: "light",
};

export const metadata: Metadata = {
  title: "Student Academic Portal — Smart Attendance",
  description: "Official student attendance portal, face registration, profile settings, and attendance correction requests.",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: "/icons/icon-192.png",
    apple: "/icons/apple-touch-icon.png",
  },
  appleWebApp: {
    capable: true,
    statusBarStyle: "default",
    title: "Smart Student",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="h-full bg-[#FAF7F2] text-stone-900 antialiased selection:bg-stone-200">
      <body className="min-h-full flex flex-col font-sans bg-[#FAF7F2] text-stone-900">
        <LiveSyncBootstrap />
        <div className="flex-1">{children}</div>
      </body>
    </html>
  );
}

