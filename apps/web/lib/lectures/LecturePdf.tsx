import { Document, Font, Page, StyleSheet, Text, pdf } from "@react-pdf/renderer";
import type { ExportOptions, Section } from "./export";

let registered = false;

const styles = StyleSheet.create({
  page: { padding: 40, color: "#171512", fontSize: 11, lineHeight: 1.5 },
  title: { fontSize: 23, marginBottom: 8 },
  heading: { fontSize: 16, marginTop: 12, marginBottom: 4 },
  paragraph: { marginBottom: 6 },
  time: { color: "#54409a", fontSize: 10 },
});

export function lecturePdf({ title, locale }: ExportOptions, blocks: Section[]) {
  const wide = /[^\u0000-\u024f\u2000-\u206f]/u;
  const needsFont = wide.test(title) || blocks.some(({ heading, items }) =>
    wide.test(heading) || items.some(({ text }) => wide.test(text)),
  );
  if (needsFont && !registered) {
    Font.register({ family: "Lecture HK", src: location.origin + "/media-assets/noto-hk.otf" });
    registered = true;
  }
  return pdf(<Document title={title} language={locale}>
    <Page size="A4" style={[styles.page, { fontFamily: needsFont ? "Lecture HK" : "Helvetica" }]}>
      <Text style={styles.title}>{title}</Text>
      {blocks.map(({ heading, items, bullets }) => [
        <Text key={heading} style={styles.heading} minPresenceAhead={28}>{heading}</Text>,
        ...items.map(({ text, time }, i) => <Text key={heading + i} style={styles.paragraph}>
          {time && <Text style={styles.time}>{time + "  "}</Text>}
          {bullets && "• "}{text}
        </Text>),
      ])}
    </Page>
  </Document>).toBlob();
}
