"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { Suspense } from "react";

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

interface DQResult {
  rule_name: string;
  severity: string;
  violation_count: number;
}

interface RunResult {
  success: boolean;
  spec_name: string;
  target: string;
  row_counts: Record<string, number>;
  dq_results: DQResult[];
  load_stats: { rows_loaded: number } | null;
  fail_violations: DQResult[];
}

export default function QuarantinePage() {
  return (
    <Suspense fallback={<p className="text-gray-500 text-sm">Loading...</p>}>
      <QuarantineView />
    </Suspense>
  );
}

function QuarantineView() {
  const searchParams = useSearchParams();
  const specName = searchParams.get("spec");

  const [runResult, setRunResult] = useState<RunResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);

  useEffect(() => {
    if (!specName) return;

    setLoading(true);
    setFetchError(null);

    fetch(`${API_URL}/specs/${encodeURIComponent(specName)}/status`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<RunResult>;
      })
      .then((data) => {
        setRunResult(data);
        setLoading(false);
      })
      .catch((err: unknown) => {
        setFetchError(err instanceof Error ? err.message : String(err));
        setLoading(false);
      });
  }, [specName]);

  return (
    <div className="max-w-5xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold">Quarantine Review</h1>
          {specName && (
            <p className="text-gray-500 text-sm mt-1">
              Pipeline: <span className="font-medium text-gray-700">{specName}</span>
            </p>
          )}
        </div>
        <Link
          href="/"
          className="text-sm text-gray-600 hover:text-gray-900 transition-colors"
        >
          Back to Pipelines
        </Link>
      </div>

      {!specName && (
        <div className="bg-yellow-50 border border-yellow-200 text-yellow-800 rounded-md px-4 py-3 text-sm">
          No pipeline selected. Go to{" "}
          <Link href="/" className="underline">
            Pipelines
          </Link>{" "}
          and click View on a pipeline row.
        </div>
      )}

      {specName && loading && (
        <p className="text-gray-500 text-sm">Loading last run status...</p>
      )}

      {specName && fetchError && (
        <div className="bg-red-50 border border-red-200 text-red-700 rounded-md px-4 py-3 text-sm">
          Failed to load run status: {fetchError}
        </div>
      )}

      {runResult && (
        <>
          <div className="flex items-center gap-3 mb-6">
            <span
              className={`inline-block rounded-full px-3 py-1 text-xs font-semibold border ${
                runResult.success
                  ? "bg-green-50 text-green-700 border-green-200"
                  : "bg-red-50 text-red-700 border-red-200"
              }`}
            >
              Last run: {runResult.success ? "Success" : "Failed"}
            </span>
            {runResult.load_stats && (
              <span className="text-sm text-gray-500">
                {runResult.load_stats.rows_loaded.toLocaleString()} rows loaded
              </span>
            )}
          </div>

          {runResult.dq_results.length === 0 ? (
            <p className="text-gray-500 text-sm">
              No DQ violations recorded for this run.
            </p>
          ) : (
            <div className="bg-white rounded-lg border border-gray-200 overflow-hidden">
              <table className="min-w-full divide-y divide-gray-200 text-sm">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-4 py-3 text-left font-medium text-gray-600">
                      Rule Name
                    </th>
                    <th className="px-4 py-3 text-left font-medium text-gray-600">
                      Severity
                    </th>
                    <th className="px-4 py-3 text-right font-medium text-gray-600">
                      Violation Count
                    </th>
                    <th className="px-4 py-3 text-left font-medium text-gray-600">
                      Status
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {runResult.dq_results.map((dq, idx) => {
                    const passed = dq.violation_count === 0;
                    return (
                      <tr key={idx} className="hover:bg-gray-50">
                        <td className="px-4 py-3 font-medium">{dq.rule_name}</td>
                        <td className="px-4 py-3">
                          <SeverityBadge severity={dq.severity} />
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums">
                          {dq.violation_count.toLocaleString()}
                        </td>
                        <td className="px-4 py-3">
                          {passed ? (
                            <span className="inline-block text-green-700 bg-green-50 border border-green-200 rounded-full px-2 py-0.5 text-xs font-medium">
                              pass
                            </span>
                          ) : (
                            <span className="inline-block text-red-700 bg-red-50 border border-red-200 rounded-full px-2 py-0.5 text-xs font-medium">
                              fail
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function SeverityBadge({ severity }: { severity: string }) {
  const s = severity.toLowerCase();

  if (s === "fail") {
    return (
      <span className="inline-block bg-red-100 text-red-700 border border-red-200 rounded-full px-2 py-0.5 text-xs font-medium">
        fail
      </span>
    );
  }
  if (s === "quarantine") {
    return (
      <span className="inline-block bg-amber-100 text-amber-700 border border-amber-200 rounded-full px-2 py-0.5 text-xs font-medium">
        quarantine
      </span>
    );
  }
  if (s === "warn") {
    return (
      <span className="inline-block bg-yellow-100 text-yellow-700 border border-yellow-200 rounded-full px-2 py-0.5 text-xs font-medium">
        warn
      </span>
    );
  }
  // fallback
  return (
    <span className="inline-block bg-gray-100 text-gray-600 border border-gray-200 rounded-full px-2 py-0.5 text-xs font-medium">
      {severity}
    </span>
  );
}
