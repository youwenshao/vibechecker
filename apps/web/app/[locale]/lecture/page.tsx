import { getTranslations, setRequestLocale } from "next-intl/server";
import { SectionPage } from "../../../components/SectionPage";
import { LecturePreview } from "../../../components/LecturePreview";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "lecture" });
  return { title: t("pageTitle"), description: t("intro") };
}

export default async function LecturePage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  return (
    <SectionPage locale={locale} current="lecture">
      <LecturePreview />
    </SectionPage>
  );
}
