"use client";
import { useState, useMemo } from "react";
import { usePack } from "./Pack";

export type Column<T> = {
  key: keyof T | string;
  label: string;
  render?: (row: T) => React.ReactNode;
  sortable?: boolean;
};

export default function DataTable<T extends Record<string, unknown>>({
  columns,
  rows,
  rowKey,
  actions,
  emptyMessage = "No records found",
}: {
  columns: Column<T>[];
  rows: T[];
  rowKey: keyof T;
  actions?: (row: T) => React.ReactNode;
  emptyMessage?: string;
}) {
  const { t } = usePack();
  const [query, setQuery] = useState("");
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  const filtered = useMemo(() => {
    const q = query.toLowerCase();
    return rows.filter((row) =>
      Object.values(row).some((v) => String(v).toLowerCase().includes(q))
    );
  }, [rows, query]);

  const sorted = useMemo(() => {
    if (!sortKey) return filtered;
    return [...filtered].sort((a, b) => {
      const av = a[sortKey] ?? "";
      const bv = b[sortKey] ?? "";
      const an = Number(av);
      const bn = Number(bv);
      if (!isNaN(an) && !isNaN(bn)) {
        return sortDir === "asc" ? an - bn : bn - an;
      }
      return sortDir === "asc"
        ? String(av).localeCompare(String(bv))
        : String(bv).localeCompare(String(av));
    });
  }, [filtered, sortKey, sortDir]);

  function toggleSort(key: string) {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
  }

  return (
    <div>
      <div className="mb-4">
        <input
          type="search"
          placeholder="Search…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="w-full max-w-sm bg-mantle border border-surface0 rounded-lg px-3 py-2 text-text text-sm focus:outline-none focus:border-mauve"
        />
      </div>
      <div className="overflow-x-auto rounded-xl border border-surface0">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-surface0">
              {columns.map((col) => (
                <th
                  key={String(col.key)}
                  onClick={() => col.sortable && toggleSort(String(col.key))}
                  className={`px-4 py-3 text-left text-xs font-medium text-overlay0 uppercase tracking-wider ${
                    col.sortable ? "cursor-pointer hover:text-text" : ""
                  }`}
                >
                  {t(col.label)}
                  {sortKey === String(col.key) && (
                    <span className="ml-1">{sortDir === "asc" ? "↑" : "↓"}</span>
                  )}
                </th>
              ))}
              {actions && (
                <th className="px-4 py-3 text-right text-xs font-medium text-overlay0 uppercase tracking-wider">
                  Actions
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {sorted.length === 0 ? (
              <tr>
                <td
                  colSpan={columns.length + (actions ? 1 : 0)}
                  className="px-4 py-8 text-center text-subtext0"
                >
                  {t(emptyMessage)}
                </td>
              </tr>
            ) : (
              sorted.map((row) => (
                <tr
                  key={String(row[rowKey])}
                  className="border-b border-surface0/50 hover:bg-mantle/50 transition-colors"
                >
                  {columns.map((col) => (
                    <td key={String(col.key)} className="px-4 py-3 text-text">
                      {col.render
                        ? col.render(row)
                        : String(row[String(col.key)] ?? "")}
                    </td>
                  ))}
                  {actions && (
                    <td className="px-4 py-3 text-right">
                      {actions(row)}
                    </td>
                  )}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      <p className="text-subtext0 text-xs mt-2">
        {sorted.length} of {rows.length} records
      </p>
    </div>
  );
}
