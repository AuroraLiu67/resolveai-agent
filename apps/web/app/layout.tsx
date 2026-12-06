import type { Metadata } from "next";
import "./styles.css";

export const metadata: Metadata = {
  title: "ResolveAI Operations Console",
  description: "Safe ecommerce customer operations agent demo",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="zh-CN"><body>{children}</body></html>;
}
