import type { Metadata } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans, Nunito } from "next/font/google";
import { AppHeader } from "@/components/AppHeader";
import "./globals.css";
import { CardPreview } from "@/components/ui/CardPreview";

const nunito = Nunito({ subsets: ["latin"], weight: ["600", "700", "800"], variable: "--font-nunito" });
const plexSans = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-plex-sans" });
const plexMono = IBM_Plex_Mono({ subsets: ["latin"], weight: ["400", "600"], variable: "--font-plex-mono" });

export const metadata: Metadata = {
  title: "Commander Constellate",
  description: "See the synergies, Commander Bracket and power level of your Commander decks.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${nunito.variable} ${plexSans.variable} ${plexMono.variable}`}>
      <body>
        <AppHeader />
        <main>{children}</main>
        <CardPreview />
      </body>
    </html>
  );
}
