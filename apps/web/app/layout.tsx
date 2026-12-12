import type { Metadata, Viewport } from "next";
import "@fontsource-variable/inter/wght.css";
import "@fontsource/instrument-serif/400.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "Receiptor AI | Expense intelligence",
  icons: {icon: "/receiptor-icon.svg", apple: "/receiptor-192.png"},
  appleWebApp: {capable:true, title:"Receiptor"},
  description: "Turn receipt batches into a traceable expense ledger with source review, historical FX, and reports.",
};

export const viewport: Viewport = {themeColor:"#ffffff"};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
