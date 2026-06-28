"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

const NAV_ITEMS = [
  { href: "/market", label: "市场模块" },
  { href: "/personal", label: "个人模块" },
  { href: "/archive", label: "历史归档" },
  { href: "/settings", label: "推送设置" },
];

export function AppShell({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();

  async function logout() {
    await fetch("/auth/logout", {
      method: "POST",
      credentials: "include",
    });
    router.push("/login");
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <p className="brand-kicker">Commercial v1</p>
          <h1>美股投研终端</h1>
          <p>市场模块与个人模块分离的单用户专业终端。</p>
        </div>
        <nav className="nav">
          {NAV_ITEMS.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={pathname === item.href ? "nav-link active" : "nav-link"}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <button className="ghost-button" onClick={logout}>
          退出登录
        </button>
      </aside>
      <main className="content">
        <header className="page-hero">
          <div>
            <p className="eyebrow">Single-User Professional Terminal</p>
            <h2>{title}</h2>
          </div>
          <p className="hero-copy">{description}</p>
        </header>
        {children}
      </main>
    </div>
  );
}
