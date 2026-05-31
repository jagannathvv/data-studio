"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

interface SpecSummary {
  name: string;
  version: string;
}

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

type RunState =
  | { status: "idle" }
  | { status: "running" }
  | { status: "done"; result: RunResult }
  | { status: "error"; message: string };

export default function PipelineListPage() {
  const [specs, setSpecs] = useState<SpecSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [runStates, setRunStates] = useState<Record<string, RunState>>({});

  useEffect(() => {
    fetch(`${API_URL}/specs`)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<SpecSummary[]>;
      })
      .then((data) => {
        setSpecs(data);
        setLoading(false);
      })
      .catch((err: unknown) => {
        setFetchError(err instanceof Error ? err.message : String(err));
        setLoading(false);
      });
  }, []);

  function setRunState(name: string, state: RunState) {
    setRunStates((prev) => ({ ...prev, [name]: state }));
  }

  async function handleRun(name: string) {
    setRunState(name, { status: "running" });
    try {
      const res = await fetch(`${API_URL}/specs/${name}/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target: "duckdb" }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const result = (await res.json()) as RunResult;
      setRunState(name, { status: "done", result });
    } catch (err: unknown) {
      setRunState(name, {
        status: "error",
        message: err instanceof Error ? err.message : String(err),
      });
    }
  }

  return (
    <div className="max-w-5xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-semibold">Pipelines</h1>
        <Link
          href="/onboard"
          className="bg-blue-600 text-white px-4 py-2 rounded-md text-sm font-medium hover:bg-blue-700 transition-colors"
        >
          New Pipeline
        </Link>
      </div>

      {loading && (
        <p className="text-gray-500 text-sm">Loading pipelines...</p>
      )}

      {fetchError && (
        <div className="bg-red-50 border border-red-200 text-red-700 rounded-md px-4 py-3 text-sm">
          Failed to load pipelines: {fetchError}
        </div>
      )}

      {!loading && !fetchError && specs.length === 0 && (
        <p className="text-gray-500 text-sm">
          No pipelines yet.{" "}
          <Link href="/onboard" className="text-blue-600 hover:underline">
            Create one
          </Link>
          .
        </p>
      )}

      {specs.length > 0 && (
        <div className="bg-white rounded-lg border border-gray-200 overflow-hidden">
          <table className="min-w-full divide-y divide-gray-200 text-sm">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left font-medium text-gray-600">
                  Name
                </th>
                <th className="px-4 py-3 text-left font-medium text-gray-600">
                  Version
                </th>
                <th className="px-4 py-3 text-left font-medium text-gray-600">
                  Status
                </th>
                <th className="px-4 py-3 text-right font-medium text-gray-600">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {specs.map((spec) => {
                const runState: RunState =
                  runStates[spec.name] ?? { status: "idle" };
                return (
                  <tr key={spec.name} className="hover:bg-gray-50">
                    <td className="px-4 py-3 font-medium">{spec.name}</td>
                    <td className="px-4 py-3 text-gray-500">{spec.version}</td>
                    <td className="px-4 py-3">
                      <RunStatusBadge state={runState} />
                    </td>
                    <td className="px-4 py-3 text-right space-x-2">
                      <button
                        onClick={() => handleRun(spec.name)}
                        disabled={runState.status === "running"}
                        className="inline-flex items-center gap-1 bg-green-600 text-white px-3 py-1.5 rounded text-xs font-medium hover:bg-green-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                      >
                        {runState.status === "running" ? (
                          <>
                            <Spinner />
                            Running...
                          </>
                        ) : (
                          "Run"
                        )}
                      </button>
                      <Link
                        href={`/quarantine?spec=${encodeURIComponent(spec.name)}`}
                        className="inline-block bg-gray-100 text-gray-700 px-3 py-1.5 rounded text-xs font-medium hover:bg-gray-200 transition-colors"
                      >
                        View
                      </Link>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function RunStatusBadge({ state }: { state: RunState }) {
  if (state.status === "idle") return null;
  if (state.status === "running") {
    return (
      <span className="inline-flex items-center gap-1 text-blue-700 bg-blue-50 border border-blue-200 rounded-full px-2 py-0.5 text-xs font-medium">
        <Spinner />
        Running
      </span>
    );
  }
  if (state.status === "error") {
    return (
      <span
        title={state.message}
        className="inline-block text-red-700 bg-red-50 border border-red-200 rounded-full px-2 py-0.5 text-xs font-medium"
      >
        Error
      </span>
    );
  }
  // done
  const { result } = state;
  return result.success ? (
    <span className="inline-block text-green-700 bg-green-50 border border-green-200 rounded-full px-2 py-0.5 text-xs font-medium">
      Success
    </span>
  ) : (
    <span className="inline-block text-red-700 bg-red-50 border border-red-200 rounded-full px-2 py-0.5 text-xs font-medium">
      Failed
    </span>
  );
}

function Spinner() {
  return (
    <svg
      className="animate-spin h-3 w-3"
      xmlns="http://www.w3.org/2000/svg"
      fill="none"
      viewBox="0 0 24 24"
      aria-hidden="true"
    >
      <circle
        className="opacity-25"
        cx="12"
        cy="12"
        r="10"
        stroke="currentColor"
        strokeWidth="4"
      />
      <path
        className="opacity-75"
        fill="currentColor"
        d="M4 12a8 8 0 018-8v8H4z"
      />
    </svg>
  );
}
