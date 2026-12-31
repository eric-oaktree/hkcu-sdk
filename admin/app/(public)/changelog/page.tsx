import fs from "fs";
import path from "path";
import { markedWithIds } from "@/lib/marked-with-ids";

export const metadata = {
  title: "Changelog — HKCU SDK",
};

export default async function ChangelogPage() {
  const content = fs.readFileSync(
    path.join(process.cwd(), "content", "change_log.md"),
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
