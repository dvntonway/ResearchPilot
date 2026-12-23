export interface ApiErrorDetail {
  code: string;
  message: string;
  request_id: string;
  details: unknown;
}

export interface ApiErrorEnvelope {
  error: ApiErrorDetail;
}

export interface UserResponse {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export type DocumentStatus = "pending" | "processing" | "ready" | "failed";

export interface DocumentResponse {
  id: string;
  filename: string;
  content_type: string;
  file_size_bytes: number;
  file_hash: string;
  status: DocumentStatus;
  error_message: string | null;
  chunk_count: number;
  embedding_model: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedDocumentsResponse {
  items: DocumentResponse[];
  total: number;
  skip: number;
  limit: number;
}

export interface Citation {
  source_number: number;
  chunk_id: string;
  document_id: string;
  filename: string;
  chunk_index: number;
  page_number: number | null;
  score: number;
  excerpt: string;
}

export interface AskResponse {
  question: string;
  answer: string;
  citations: Citation[];
  model_used: string;
}

export interface SearchChunkResult {
  chunk_id: string;
  document_id: string;
  filename: string;
  chunk_index: number;
  page_number: number | null;
  score: number;
  content: string;
  excerpt: string;
}

export interface SearchResponse {
  query: string;
  results: SearchChunkResult[];
  embedding_model: string;
}

export interface ResearchTurn {
  id: string;
  question: string;
  answer: string;
  citations: Citation[];
  model_used: string;
  scopedDocumentIds: string[];
  createdAt: string;
}

export interface ResearchSession {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  turns: ResearchTurn[];
}
