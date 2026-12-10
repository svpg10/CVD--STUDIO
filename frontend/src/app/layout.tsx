import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CVD Studio",
  authors: [{ name: "Venkat Pranav" }, { name: "Santhosh" }, { name: "Sachin" }],
  description: "Model vertical and horizontal LPCVD batch reactors: heater zones, gas flow and deposition kinetics, with wafer-by-wafer film thickness and uniformity.",
  openGraph: {
    title: "CVD Studio",
    description: "Reduced-order LPCVD reactor model that predicts wafer-to-wafer film thickness and uniformity.",
    type: "website",
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
