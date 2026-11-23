import { notFound } from "next/navigation";
import { connection } from "next/server";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { SectionPage } from "../../../components/SectionPage";
import { lectureCapability } from "../../../lib/server/transcriptions";

export function generateStaticParams() {
  return [{ policy: "privacy" }, { policy: "terms" }];
}
export async function generateMetadata({ params }: { params: Promise<{ locale: string; policy: string }> }) {
  const { locale, policy } = await params;
  if (policy !== "privacy" && policy !== "terms") notFound();
  const t = await getTranslations({ locale });
  return { title: `${t("policy." + policy)} · ${t("chrome.brand")}` };
}
export default async function Policy({
  params,
}: {
  params: Promise<{ locale: string; policy: string }>;
}) {
  const { locale, policy } = await params;
  if (policy !== "privacy" && policy !== "terms") notFound();
  setRequestLocale(locale);
  const t = await getTranslations({ locale, namespace: "policy" });
  if (policy === "privacy") await connection();
  const lecture = policy === "privacy" ? await getTranslations({ locale, namespace: "lectures" }) : null;
  const processors = lecture ? await lectureCapability() : null;
  const sections =
    policy === "privacy" ? ["data", "purpose", "lectures", "study", "transfers", "rights"] : ["use", "limits", "beta"];
  return (
    <SectionPage locale={locale} className="method-page policy-page">
      <h1>{t(policy)}</h1>
      {sections.map((k) => (
        <section className="report-evidence" key={k}>
          <h2>{t(k + "Title")}</h2>
          <p>{t(k)}</p>
          {k === "purpose" && <p>{t("features")}</p>}
          {k === "lectures" && <>
            {lecture && processors && <p>{t("lectureProcessors", {
              primary: lecture("processor." + processors.primary.replace(".", "-")),
              fallback: lecture("processor." + processors.fallback.replace(".", "-")),
            })}</p>}
            <p>{t("deepSeek")}</p>
          </>}
        </section>
      ))}
      <a className="mail" href="mailto:hello@vibechecker.io">hello@vibechecker.io</a>
    </SectionPage>
  );
}
