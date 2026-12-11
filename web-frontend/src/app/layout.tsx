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
  title: "Smart Attendance — Campus Face Attendance Platform",
  description: "Proxy-free, offline-ready AI face attendance platform for universities and colleges.",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: "/icons/icon-192.png",
    apple: "/icons/apple-touch-icon.png",
  },
  appleWebApp: {
    capable: true,
    statusBarStyle: "default",
    title: "Smart Attendance",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="en"
      className="h-full antialiased bg-[#FAF7F2]"
    >
      <body className="min-h-full flex flex-col bg-[#FAF7F2] text-stone-900 antialiased selection:bg-stone-200 selection:text-stone-900">
        <LiveSyncBootstrap />
        {children}
      </body>
    </html>
  );
}
