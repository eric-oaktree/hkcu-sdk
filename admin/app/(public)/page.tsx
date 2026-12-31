import fs from "fs";
import path from "path";
import { markedWithIds } from "@/lib/marked-with-ids";

export const metadata = {
  title: "Rules Guide — HKCU SDK",
};

export default async function RulesPage() {
  const content = fs.readFileSync(
    path.join(process.cwd(), "content", "rules_guide.md"),
    "utf-8"
  );
  const html = await markedWithIds.parse(content);

  return (
    <article
      className="prose prose-mocha max-w-none"
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
