"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

interface FormState {
  pipelineName: string;
  sourceTable: string;
  primaryKey: string;
  bronzeTable: string;
}

export default function OnboardPage() {
  const router = useRouter();

  const [form, setForm] = useState<FormState>({
    pipelineName: "",
    sourceTable: "",
    primaryKey: "",
    bronzeTable: "",
  });

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    const { name, value } = e.target;
    setForm((prev) => ({ ...prev, [name]: value }));
  }

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);

    const { pipelineName, sourceTable, primaryKey, bronzeTable } = form;

    if (!pipelineName || !sourceTable || !primaryKey || !bronzeTable) {
      setError("All fields are required.");
      return;
    }

    const spec = {
      name: pipelineName,
      source: {
        adapter: "postgres",
        connection_ref: "POSTGRES_DSN",
        table: sourceTable,
        primary_key: primaryKey.split(",").map((s) => s.trim()).filter(Boolean),
      },
      bronze: { table: bronzeTable },
      models: [],
      dq_rules: [],
    };

    setSubmitting(true);
    try {
      const res = await fetch(`${API_URL}/specs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(spec),
      });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`HTTP ${res.status}: ${text}`);
      }
      router.push("/");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : String(err));
      setSubmitting(false);
    }
  }

  return (
    <div className="max-w-xl mx-auto">
      <h1 className="text-2xl font-semibold mb-6">New Pipeline</h1>

      <form
        onSubmit={handleSubmit}
        className="bg-white rounded-lg border border-gray-200 p-6 space-y-5"
      >
        <Field
          label="Pipeline Name"
          name="pipelineName"
          value={form.pipelineName}
          onChange={handleChange}
          placeholder="e.g. orders_pipeline"
        />
        <Field
          label="Source Table"
          name="sourceTable"
          value={form.sourceTable}
          onChange={handleChange}
          placeholder="e.g. public.orders"
        />
        <Field
          label="Primary Key(s)"
          name="primaryKey"
          value={form.primaryKey}
          onChange={handleChange}
          placeholder="e.g. id  (comma-separate multiple)"
        />
        <Field
          label="Bronze Table Name"
          name="bronzeTable"
          value={form.bronzeTable}
          onChange={handleChange}
          placeholder="e.g. bronze.orders"
        />

        {error && (
          <div className="bg-red-50 border border-red-200 text-red-700 rounded-md px-4 py-3 text-sm">
            {error}
          </div>
        )}

        <div className="flex items-center gap-3 pt-2">
          <button
            type="submit"
            disabled={submitting}
            className="bg-blue-600 text-white px-5 py-2 rounded-md text-sm font-medium hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {submitting ? "Saving..." : "Save Spec"}
          </button>
          <button
            type="button"
            onClick={() => router.push("/")}
            className="text-gray-600 text-sm hover:text-gray-900 transition-colors"
          >
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
}

function Field({
  label,
  name,
  value,
  onChange,
  placeholder,
}: {
  label: string;
  name: string;
  value: string;
  onChange: (e: React.ChangeEvent<HTMLInputElement>) => void;
  placeholder?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label
        htmlFor={name}
        className="text-sm font-medium text-gray-700"
      >
        {label}
      </label>
      <input
        id={name}
        name={name}
        type="text"
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        className="border border-gray-300 rounded-md px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
      />
    </div>
  );
}
