import type { ReactNode } from "react";

import "./globals.css";

export const metadata = {
  title: "美股投研终端",
  description: "可商业化的单用户美股投研终端",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: ReactNode;
}>) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
