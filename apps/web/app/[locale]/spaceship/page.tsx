import { getTranslations, setRequestLocale } from "next-intl/server";
import { SectionPage } from "../../../components/SectionPage";
import { SpaceshipPreview } from "../../../components/SpaceshipPreview";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "spaceship" });
  return { title: t("pageTitle"), description: t("intro") };
}

export default async function SpaceshipPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  return (
    <SectionPage locale={locale} current="spaceship">
      <SpaceshipPreview />
    </SectionPage>
  );
}
