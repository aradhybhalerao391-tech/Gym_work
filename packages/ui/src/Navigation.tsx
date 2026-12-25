import * as React from "react";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { Button } from "./Button";
import { EmptyState, ErrorState, Skeleton } from "./Layout";

export interface TabItem {
  id: string;
  label: string;
  count?: number;
}

export function Tabs({
  items,
  activeId,
  onChange,
  label = "Section tabs",
}: {
  items: TabItem[];
  activeId: string;
  onChange: (id: string) => void;
  label?: string;
}) {
  return (
    <div role="tablist" aria-label={label} className="flex items-center gap-1 overflow-x-auto border-b border-[var(--rg-border)]">
      {items.map((item) => {
        const active = item.id === activeId;
        return (
          <button
            key={item.id}
            role="tab"
            type="button"
            aria-selected={active}
            onClick={() => onChange(item.id)}
            className={`relative cursor-pointer whitespace-nowrap px-3.5 py-3 text-[12px] font-semibold uppercase tracking-[0.08em] transition-colors ${
              active ? "text-[var(--rg-gold)]" : "text-[var(--rg-stone)] hover:text-[var(--rg-ivory)]"
            }`}
          >
            <span>{item.label}</span>
            {item.count !== undefined ? (
              <span className="ml-2 rounded-[3px] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] px-1.5 py-0.5 text-[10px] rg-tnum text-[var(--rg-stone)]">
                {item.count}
              </span>
            ) : null}
            {active ? <span className="absolute inset-x-0 -bottom-px h-[2px] bg-[var(--rg-gold)]" /> : null}
          </button>
        );
      })}
    </div>
  );
}

export function Pagination({
  total,
  shown,
  hasMore,
  loading,
  onLoadMore,
}: {
  total?: number;
  shown: number;
  hasMore: boolean;
  loading?: boolean;
  onLoadMore: () => void;
}) {
  return (
    <div className="flex items-center justify-between gap-4 py-3 text-[12px] text-[var(--rg-stone)]">
      <span className="rg-tnum tracking-[0.02em]">
        Showing {shown}
        {total !== undefined ? ` of ${total}` : ""}
      </span>
      {hasMore ? (
        <Button size="sm" variant="secondary" loading={loading} onClick={onLoadMore}>
          Load more
        </Button>
      ) : null}
    </div>
  );
}

export interface DataColumn<T> {
  key: string;
  header: string;
  align?: "left" | "right";
  sortable?: boolean;
  render: (row: T) => React.ReactNode;
  sortValue?: (row: T) => string | number;
  width?: string;
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  loading = false,
  error = null,
  onRetry,
  emptyTitle = "No records yet",
  emptyDescription = "Records will appear here once created.",
  onRowClick,
  caption,
}: {
  columns: Array<DataColumn<T>>;
  rows: T[];
  rowKey: (row: T) => string;
  loading?: boolean;
  error?: { message: string; requestId?: string } | null;
  onRetry?: () => void;
  emptyTitle?: string;
  emptyDescription?: string;
  onRowClick?: (row: T) => void;
  caption?: string;
}) {
  const [sortKey, setSortKey] = React.useState<string | null>(null);
  const [sortDir, setSortDir] = React.useState<"asc" | "desc">("asc");

  const sortedRows = React.useMemo(() => {
    if (!sortKey) return rows;
    const col = columns.find((c) => c.key === sortKey);
    if (!col?.sortValue) return rows;
    const fn = col.sortValue;
    return [...rows].sort((a, b) => {
      const av = fn(a);
      const bv = fn(b);
      if (av === bv) return 0;
      const cmp = av < bv ? -1 : 1;
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [rows, columns, sortKey, sortDir]);

  if (error) {
    return <ErrorState message={error.message} requestId={error.requestId} onRetry={onRetry} />;
  }

  if (loading && rows.length === 0) {
    return (
      <div className="space-y-3 rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-4">
        <Skeleton className="h-6 w-full" />
        <Skeleton className="h-9 w-full" />
        <Skeleton className="h-9 w-full" />
        <Skeleton className="h-9 w-full" />
      </div>
    );
  }

  if (!loading && rows.length === 0) {
    return <EmptyState title={emptyTitle} description={emptyDescription} />;
  }

  const toggleSort = (col: DataColumn<T>) => {
    if (!col.sortable) return;
    if (sortKey === col.key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(col.key);
      setSortDir("asc");
    }
  };

  return (
    <div className="overflow-x-auto rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] shadow-[var(--rg-shadow-panel)]">
      <table className="w-full border-collapse text-left text-[13px]">
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        <thead className="sticky top-0 border-b border-[var(--rg-border)] bg-[var(--rg-ink)]">
          <tr>
            {columns.map((col) => {
              const active = sortKey === col.key;
              const ariaSort = col.sortable ? (active ? (sortDir === "asc" ? "ascending" : "descending") : "none") : undefined;
              return (
                <th
                  key={col.key}
                  scope="col"
                  aria-sort={ariaSort}
                  style={col.width ? { width: col.width } : undefined}
                  className={`whitespace-nowrap px-3.5 py-3 text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--rg-stone-dim)] ${
                    col.align === "right" ? "text-right" : "text-left"
                  }`}
                >
                  {col.sortable ? (
                    <button
                      type="button"
                      onClick={() => toggleSort(col)}
                      className="inline-flex cursor-pointer items-center gap-1 uppercase tracking-[0.12em] hover:text-[var(--rg-ivory)]"
                    >
                      <span>{col.header}</span>
                      {active ? (
                        sortDir === "asc" ? (
                          <ArrowUp className="h-3 w-3 text-[var(--rg-gold)]" aria-hidden="true" />
                        ) : (
                          <ArrowDown className="h-3 w-3 text-[var(--rg-gold)]" aria-hidden="true" />
                        )
                      ) : (
                        <ArrowUpDown className="h-3 w-3 opacity-50" aria-hidden="true" />
                      )}
                    </button>
                  ) : (
                    col.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--rg-border)]">
          {sortedRows.map((row) => {
            const key = rowKey(row);
            return (
              <tr
                key={key}
                tabIndex={onRowClick ? 0 : undefined}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                onKeyDown={
                  onRowClick
                    ? (e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          onRowClick(row);
                        }
                      }
                    : undefined
                }
                className={`transition-colors ${
                  onRowClick ? "cursor-pointer hover:bg-[rgba(229,185,79,0.045)]" : "hover:bg-[rgba(245,240,230,0.018)]"
                }`}
              >
                {columns.map((col) => (
                  <td
                    key={col.key}
                    className={`px-3.5 py-3 align-middle text-[var(--rg-ivory-dim)] ${
                      col.align === "right" ? "text-right rg-tnum" : "text-left"
                    }`}
                  >
                    {col.render(row)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
