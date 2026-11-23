import { getTranslations, setRequestLocale } from "next-intl/server";
import { SectionPage } from "../../../components/SectionPage";
import { LectureLibrary } from "../../../components/lectures/LectureLibrary";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale });
  return { title: t("lectures.title") + " · " + t("chrome.brand"), description: t("lectures.intro") };
}

export default async function LecturesPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  return <SectionPage locale={locale} current="lectures" className="lecture-page"><LectureLibrary /></SectionPage>;
}
