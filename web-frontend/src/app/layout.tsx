import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import LiveSyncBootstrap from "@/components/LiveSyncBootstrap";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const viewport: Viewport = {
  themeColor: "#FAF7F2",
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
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased bg-[#FAF7F2]`}
    >
      <body className="min-h-full flex flex-col bg-[#FAF7F2] text-stone-900 antialiased selection:bg-stone-200 selection:text-stone-900">
        <LiveSyncBootstrap />
        {children}
      </body>
    </html>
  );
}
