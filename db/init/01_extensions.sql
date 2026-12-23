-- Local Docker Postgres initialization script (runs once on empty volume).
-- On Supabase production, enable pgvector via Dashboard -> Extensions or owner SQL.
CREATE EXTENSION IF NOT EXISTS vector;
