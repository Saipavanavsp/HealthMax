import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/knowledge",
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({ id: "d1" }),
}));

import { StatusBadge } from "@/components/documents/documents-view";
import { AnswerView } from "@/components/documents/knowledge-view";
import { RelevanceLine } from "@/components/documents/search-view";
import type { DocumentRecord, RagAnswer, RagSource } from "@/types/documents";

const source: RagSource = {
  id: "S1",
  source_id: "c1",
  document_id: "d1",
  document_title: "Zentara Test Protocol",
  category: "guideline",
  visibility: "library",
  source_note: "Fictional test publisher, 2026",
  page: 3,
  page_verified: true,
  section_heading: "Heart rate",
  kind: "text",
  extraction_method: "text",
  ocr_confidence: null,
  injection_suspected: false,
  similarity: 0.81,
  relevance: { method: "hybrid", rank: 1, semantic_score: 0.81, semantic_rank: 1, keyword_score: 0.4, keyword_rank: 2, rrf_score: 0.032, rerank_score: null },
  quote: "A resting heart rate between 55 and 85 beats per minute was considered typical in the programme.",
  text: "Section 1. ... A resting heart rate between 55 and 85 beats per minute was considered typical in the programme.",
  viewer_url: "/documents/d1/view?page=3&source=c1",
};

const base: RagAnswer = {
  id: "a1b2c3d4-0000",
  question: "What resting heart rate was typical?",
  task: "answer",
  conversation_id: "conv-1",
  mode: "generated",
  message: null,
  coverage: "yes",
  facts: [{ text: "A resting heart rate between 55 and 85 beats per minute was considered typical.", citations: ["S1"] }],
  explanation: "In this programme a heart rate in that band was normal.",
  explanation_note: null,
  sources: [source],
  unsupported_removed: [{ text: "Doctors recommend 200 mg of aspirin daily", reason: "number(s) 200 not found in the cited passage" }],
  urgent_notice: null,
  model: { provider: "ollama", name: "qwen3:8b", external: false },
  embedding_model: "BAAI/bge-small-en-v1.5",
  retrieval_method: "hybrid",
  stale_documents: 0,
  score_note: "Relevance scores rank passages for retrieval. They are not probabilities that a passage or an answer is correct.",
  usage: { input_tokens: 400, output_tokens: 80, total_tokens: 480 },
  latency_ms: 2100,
  notice: "This is general information, not medical advice.",
  created_at: "2026-11-13T09:00:00Z",
};

describe("AnswerView", () => {
  it("separates source facts from the AI explanation and links citations to the exact page", async () => {
    render(<AnswerView a={base} />);
    const facts = screen.getByRole("region", { name: /From the documents/ });
    expect(within(facts).getByText(/55 and 85/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: /Explanation/ })).toHaveTextContent("AI-generated interpretation");
    const link = screen.getByRole("link", { name: /Zentara Test Protocol, page 3/ });
    expect(link).toHaveAttribute("href", "/documents/d1/view?page=3&source=c1");
    expect(screen.getByText("Page verified")).toBeInTheDocument();
    expect(screen.getByText("Section: Heart rate")).toBeInTheDocument();
    expect(screen.getByText(/not probabilities/)).toBeInTheDocument();
    expect(screen.queryByText(/^Section 1/)).not.toBeInTheDocument();
    Element.prototype.scrollIntoView = vi.fn();
    await userEvent.click(screen.getByRole("button", { name: "Show source S1" }));
    expect(screen.getByText(/^Section 1/)).toBeInTheDocument(); // full passage expanded
    expect(screen.getByText(/runs on HealthMax/)).toBeInTheDocument();
    expect(screen.queryByText(/Match strength|%$/)).not.toBeInTheDocument(); // no probability-like percentages
  });

  it("discloses statements that were removed as unverifiable", () => {
    render(<AnswerView a={base} />);
    expect(screen.getByText(/1 statement was removed/)).toBeInTheDocument();
  });

  it("shows the fixed message, and no facts or sources, when evidence is insufficient", () => {
    render(<AnswerView a={{ ...base, mode: "insufficient_evidence", coverage: null, message: "The uploaded documents do not contain enough information to answer this question reliably.", facts: [], explanation: null, sources: [], unsupported_removed: [] }} />);
    expect(screen.getByText("The uploaded documents do not contain enough information to answer this question reliably.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /From the documents/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Sources")).not.toBeInTheDocument();
  });

  it("flags partial answers, OCR passages and passages with instruction-like text", () => {
    const s = { ...source, extraction_method: "ocr" as const, injection_suspected: true };
    render(<AnswerView a={{ ...base, coverage: "partly", sources: [s] }} />);
    expect(screen.getByText("The documents answer this question only in part.")).toBeInTheDocument();
    expect(screen.getByText("OCR")).toBeInTheDocument();
    expect(screen.getByText(/looks like instructions to an AI/)).toBeInTheDocument();
  });

  it("puts an urgent notice first as an alert", () => {
    render(<AnswerView a={{ ...base, urgent_notice: "Your question mentions chest pain. If this is happening now, call your local emergency number." }} />);
    expect(screen.getByRole("alert")).toHaveTextContent("emergency number");
  });

  it("labels quote-only answers", () => {
    render(<AnswerView a={{ ...base, mode: "extractive", explanation: null, model: null }} />);
    expect(screen.getByText("Quotes only")).toBeInTheDocument();
    expect(screen.getByText(/No AI text generation/)).toBeInTheDocument();
  });
});

describe("retrieval and processing display", () => {
  it("describes ranks per retrieval stage without presenting them as probabilities", () => {
    render(<p><RelevanceLine r={source.relevance} /></p>);
    expect(screen.getByText("rank 1, meaning #1 (similarity 0.81), exact words #2")).toBeInTheDocument();
  });

  it("shows the processing stage and page progress", () => {
    const d = { status: "processing", processing_stage: "ocr", pages_processed: 2, page_count: 5 } as DocumentRecord;
    render(<StatusBadge d={d} />);
    expect(screen.getByRole("status")).toHaveTextContent("Reading scanned pages (OCR) (page 2 of 5)");
    render(<StatusBadge d={{ ...d, status: "pending" }} />);
    expect(screen.getAllByRole("status")[1]).toHaveTextContent("Queued");
  });
});
