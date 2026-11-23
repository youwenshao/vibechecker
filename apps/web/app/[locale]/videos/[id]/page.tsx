import { getTranslations, setRequestLocale } from "next-intl/server";
import { notFound } from "next/navigation";
import { SectionPage } from "../../../../components/SectionPage";
import { StudyDetail } from "../../../../components/study/StudyDetail";
import { jobIdSchema } from "../../../../lib/server/transcriptions";

type Props = { params: Promise<{ locale: string; id: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale });
  return { title: t("videos.title") + " · " + t("chrome.brand"), robots: { index: false, follow: false } };
}

export default async function VideoPage({ params }: Props) {
  const { locale, id } = await params;
  if (!jobIdSchema.safeParse(id).success) notFound();
  setRequestLocale(locale);
  return <SectionPage locale={locale} current="videos" className="lecture-page"><StudyDetail id={id} key={id} /></SectionPage>;
}
