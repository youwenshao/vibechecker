import type { ReactNode } from "react";
import { getTranslations } from "next-intl/server";
import { viewerEntitlement } from "../lib/server/auth";
import { Masthead, SiteFooter, type NavSection } from "./Chrome";

export async function SectionPage({
  locale,
  current,
  className,
  children,
}: {
  locale: string;
  current?: NavSection;
  className?: string;
  children: ReactNode;
}) {
  const [t, entitlement] = await Promise.all([
    getTranslations({ locale }),
    viewerEntitlement().catch(() => null),
  ]);
  const staff = entitlement?.role === "admin" || entitlement?.role === "operator";
  return (
    <>
      <a className="skip" href="#main">{t("chrome.jump")}</a>
      <Masthead current={current} staff={staff} />
      <main id="main" tabIndex={-1} className={className ? "wrap " + className : "wrap"}>
        {children}
      </main>
      <SiteFooter />
    </>
  );
}
