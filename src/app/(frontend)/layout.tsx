import React from "react"
import type { Metadata } from "next"
import "./styles.css"

const title = "Pipline — Forex AI Terminal"
const description =
  "Monitor selected forex markets and view AI bot decisions to hold, buy, sell, or wait, with reasoning and a connector for compatible trading platforms."

export const metadata: Metadata = {
  metadataBase: new URL(
    process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000",
  ),
  title,
  description,
  robots: { follow: false, index: false },
  icons: { icon: "/favicon.svg" },
  openGraph: {
    title,
    description,
  },
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-white text-zinc-950 antialiased">
        <div id="root" tabIndex={-1}>
          {children}
        </div>
      </body>
    </html>
  )
}
