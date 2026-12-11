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
  title: "College Administrator Portal — Smart Attendance",
  description: "Whole college attendance intelligence across all engineering & science departments, HOD directories, and institutional policy enforcement.",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: "/icons/icon-192.png",
    apple: "/icons/apple-touch-icon.png",
  },
  appleWebApp: {
    capable: true,
    statusBarStyle: "default",
    title: "Smart Admin",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="h-full bg-[#FAF7F2] text-stone-900 antialiased">
      <body className="min-h-full flex flex-col font-sans bg-[#FAF7F2] text-stone-900">
        <LiveSyncBootstrap />
        <div className="flex-1">{children}</div>
      </body>
    </html>
  );
}
