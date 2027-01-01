import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { requireStaff } from "../../../lib/server/auth";
import { SectionPage } from "../../../components/SectionPage";
import { AdminConsole } from "../../../components/AdminConsole";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "admin" });
  return { title: t("pageTitle") };
}

export default async function AdminPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  const staff = await requireStaff();
  if (!staff) notFound();
  return (
    <SectionPage locale={locale} current="admin">
      <AdminConsole />
    </SectionPage>
  );
}
