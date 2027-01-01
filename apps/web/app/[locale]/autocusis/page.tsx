import { getTranslations, setRequestLocale } from "next-intl/server";
import { SectionPage } from "../../../components/SectionPage";
import { AutoCusisPreview } from "../../../components/AutoCusisPreview";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "autocusis" });
  return { title: t("pageTitle"), description: t("intro") };
}

export default async function AutoCusisPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  return (
    <SectionPage locale={locale} current="autocusis">
      <AutoCusisPreview />
    </SectionPage>
  );
}
