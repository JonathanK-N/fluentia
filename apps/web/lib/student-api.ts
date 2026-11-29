export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
let csrf = "";
async function http(input: string, init: RequestInit) {
  try { return await fetch(input, init); }
  catch { throw new ApiError(0, "Connexion interrompue. Vérifiez votre réseau puis réessayez ; seules les réponses confirmées sont enregistrées."); }
}
export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  if (method !== "GET") {
    // Le jeton change à la connexion : toujours prendre la valeur courante.
    const response = await http("/api/v1/auth/csrf/", { credentials: "same-origin", cache: "no-store" });
    if (!response.ok) throw new ApiError(response.status, "La session ne peut pas être sécurisée. Réessayez.");
    csrf = (await response.json()).csrf_token;
  }
  const response = await http(`/api/v1/${path}`, {
    method, credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/json", ...(method !== "GET" ? { "X-CSRFToken": csrf } : {}) },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof data.detail === "string" ? data.detail :
      Object.values(data).flat().filter(v => typeof v === "string").join(" ");
    throw new ApiError(response.status, message || "Cette action a échoué. Vos réponses déjà enregistrées sont conservées.");
  }
  return data as T;
}
export type Subscription = {
  status: "free" | "premium" | "expired"; plan: string | null; plan_label: string | null; premium_until: string | null; days_remaining: number;
  /** Essais d’oral de la période en cours (une tâche = un essai) ; null sans Premium actif. */
  speaking_attempts_left: number | null; speaking_attempts: number | null;
  /** Essais achetés en plus encore disponibles ; tâche 1 offerte encore disponible (sans Premium). */
  extra_attempts_left: number; free_trial_left: boolean;
};
export type Profile = { id: number; email: string; display_name: string; email_verified: boolean; editor: boolean; preferences: { live_correction: boolean; answer_sound: boolean }; subscription: Subscription };
export type SavedAnswer = { question_id: string; choice_id: string; saved: boolean; correct: boolean | null };
export type Exam = { id: string; title: string; description: string; skill: string; mode: string; version: number; question_count: number; total_points: number; duration_seconds: number };
export type Question = { id: string; position: number; statement: string; reading_passage: string; image_available: boolean; image_text: string; points: number; audio_available: boolean; audio_state: string; audio_ends_at?: string; transcript?: string; choices: {id: string; label: string}[] };
export type Attempt = {id: string; exam_id: string; status: string; skill: string; mode: string; exam_title: string; expires_at: string; server_now: string; questions?: Question[]; answers: {question_id: string; choice_id: string}[]; mock_exam_run?: number | null};
export type AttemptSummary = Pick<Attempt, "id" | "status" | "expires_at" | "skill" | "mode" | "exam_title">;
export type FinishedAttempt = AttemptSummary & { exam_id: string; submitted_at: string; correct_count: number; question_count: number; score: number | null; max_score: number | null };
export type Results = { correct_count: number; question_count: number; percentage: number; score: number; max_score: number; tcf_score: number | null; level: string | null; nclc: string | null; disclaimer: string; details: {question_id: string; selected_choice_id: string | null; correct_choice_id: string; explanation: string; points: number; statement: string; reading_passage: string; image_available: boolean; image_text: string; choices: {id: string; position: number; label: string}[]; selected_label: string | null; correct_label: string; transcript?: string}[] };

// « tcf_score » : note du barème officiel des anciennes corrections d’oral, qui avaient aussi une note Fluentia.
export type WritingCorrection = { demo: boolean; level: string; score: number; tcf_score?: number; summary: string; feedback?: string; criteria: { id: string; label: string; level?: string; score?: number; comment: string }[]; errors: { original: string; correction: string; explanation: string }[]; improved: string; advice: string[]; goal?: string; off_topic?: boolean; off_topic_reason?: string; disclaimer: string; remaining?: number; id?: number };
export type ModelAnswer = { demo: boolean; text: string; words: number };
type SubjectLink = { id: number; title: string; task_number: number; task_slug: string };
export type CorrectionPage = { id: number; status: "pending" | "running" | "done"; created_at: string; text: string; result: WritingCorrection | null; nclc: string | null; nclc_goal: number; remaining: number | null; subject: (SubjectLink & { prompt: string; min_words: number | null; max_words: number | null; cues?: string[] }) | null; next: SubjectLink | null; transcript?: { role: string; text: string }[]; seconds?: number };

/** POST dont la réponse arrive ligne par ligne (JSON par ligne) ; onLine est appelé à chaque ligne reçue. */
export async function streamLines(path: string, onLine: (line: Record<string, unknown>) => void): Promise<void> {
  const csrfResponse = await http("/api/v1/auth/csrf/", { credentials: "same-origin", cache: "no-store" });
  if (!csrfResponse.ok) throw new ApiError(csrfResponse.status, "La session ne peut pas être sécurisée. Réessayez.");
  const token = (await csrfResponse.json()).csrf_token;
  const response = await http(`/api/v1/${path}`, { method: "POST", credentials: "same-origin", cache: "no-store", headers: { "X-CSRFToken": token } });
  if (!response.ok || !response.body) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof data.detail === "string" ? data.detail : "Cette action a échoué.");
  }
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let pending = "";
  for (;;) {
    const { done, value } = await reader.read();
    pending += decoder.decode(value, { stream: !done });
    const lines = pending.split("\n");
    pending = lines.pop() ?? "";
    for (const line of lines) if (line.trim()) onLine(JSON.parse(line));
    if (done) break;
  }
  if (pending.trim()) onLine(JSON.parse(pending));
}

export async function fileRequest(path: string, method: string, body?: FormData): Promise<Response> {
  const csrfResponse = await http("/api/v1/auth/csrf/", {credentials: "same-origin", cache: "no-store"});
  if (!csrfResponse.ok) throw new ApiError(csrfResponse.status, "Impossible de sécuriser la session.");
  const token = (await csrfResponse.json()).csrf_token;
  const response = await http(`/api/v1/${path}`, {method, credentials: "same-origin", cache: "no-store", headers: {"X-CSRFToken": token}, body});
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof data.detail === "string" ? data.detail : "Document indisponible. Vérifiez votre session et la validité de la tentative.");
  }
  return response;
}

/** Envoi d’un formulaire multipart ; renvoie aussi le corps des erreurs (ex. la liste des lignes refusées). */
export async function postForm<T>(path: string, body: FormData): Promise<{ ok: boolean; status: number; data: T }> {
  const csrfResponse = await http("/api/v1/auth/csrf/", {credentials: "same-origin", cache: "no-store"});
  if (!csrfResponse.ok) throw new ApiError(csrfResponse.status, "Impossible de sécuriser la session.");
  const token = (await csrfResponse.json()).csrf_token;
  const response = await http(`/api/v1/${path}`, {method: "POST", credentials: "same-origin", cache: "no-store", headers: {"X-CSRFToken": token}, body});
  return { ok: response.ok, status: response.status, data: await response.json().catch(() => ({})) as T };
}

// Examen TCF : les 4 épreuves dans l’ordre, puis un bilan global.
export type MockStepKey = "listening" | "reading" | "writing" | "speaking";
export type MockExamCard = { id: number; title: string; parts: { key: MockStepKey; name: string; detail: string }[]; run: { id: number; finished: boolean; finished_at: string | null } | null };
type MockQcm = { level: string; step: number; nclc: string | null; attempt_id: string | null; score: number; max_score: number; correct: number; questions: number };
export type MockTask = { number: number; title: string; id: number | null; pending: boolean; level: string | null; score: number | null; skipped?: boolean };
type MockCorrected = { tasks: MockTask[]; level?: string; step?: number; score?: number; nclc?: string };
export type MockBilan = { overall: string | null; listening: MockQcm; reading: MockQcm; writing: MockCorrected; speaking: MockCorrected; pending: { kind: "writing" | "speaking"; id: number }[] };
export type MockRun = {
  id: number; title: string; started_at: string; finished_at: string | null; current: MockStepKey | null;
  steps: { key: MockStepKey; name: string; subtitle: string; detail: string; topic: string; status: "todo" | "running" | "done" }[];
  listening_attempt: string | null; reading_attempt: string | null; bilan: MockBilan | null;
};
export type MockWriting = {
  title: string; started_at: string | null; deadline: string | null; submitted: boolean; server_now: string; minutes: number; corrector: string;
  tasks: { number: number; id: number; title: string; prompt: string; genre: string; min: number; max: number; documents: { label: string; text: string }[]; name: string }[];
};
