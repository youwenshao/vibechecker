import { getTranslations, setRequestLocale } from "next-intl/server";
import { notFound } from "next/navigation";
import { LectureDetail } from "../../../../components/lectures/LectureDetail";
import { SectionPage } from "../../../../components/SectionPage";
import { jobIdSchema } from "../../../../lib/server/transcriptions";

type Props = { params: Promise<{ locale: string; id: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale });
  return { title: t("lectures.transcript") + " · " + t("chrome.brand"), robots: { index: false, follow: false } };
}

export default async function LecturePage({ params }: Props) {
  const { locale, id } = await params;
  if (!jobIdSchema.safeParse(id).success) notFound();
  setRequestLocale(locale);
  return <SectionPage locale={locale} current="lectures" className="lecture-page"><LectureDetail id={id} key={id} /></SectionPage>;
}
