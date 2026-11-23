import { getTranslations, setRequestLocale } from "next-intl/server";
import { SectionPage } from "../../../components/SectionPage";
import { StudyWorkspace } from "../../../components/study/StudyWorkspace";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale });
  return { title: t("videos.title") + " · " + t("chrome.brand"), description: t("videos.intro") };
}

export default async function VideosPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  return <SectionPage locale={locale} current="videos" className="lecture-page"><StudyWorkspace /></SectionPage>;
}
