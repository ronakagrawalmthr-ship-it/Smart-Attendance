import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { GraduationCap, ScanFace, MessageSquare, LayoutDashboard, User, Settings, Sparkles, CheckCircle2 } from "lucide-react";
import LiveSyncBootstrap from "@/components/LiveSyncBootstrap";
import "./globals.css";

export const viewport: Viewport = {
  themeColor: "#FAF7F2",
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
        <main className="flex-1">{children}</main>

        {/* Apple Deluxe Minimal Footer */}
        <footer className="border-t border-stone-200/70 bg-[#FAF7F2]/90 py-5 px-6 text-xs text-stone-500">
          <div className="max-w-6xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-3">
            <p>© 2026 University Student Portal • Campus Face Attendance</p>
          </div>
        </footer>
      </body>
    </html>
  );
}

